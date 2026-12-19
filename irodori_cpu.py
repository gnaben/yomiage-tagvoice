"""irodori-cpu（CPU だけで動く Irodori-TTS のランタイム）をつなぐ部分。macOS で使う。

irodori-cpu は別に入れておくもので、このアプリには含まれない。入っていなくても、Fish Audio 側は
今までどおり動く。Windows の経路（irodori.py の Irodori と irodori_worker.py）には手を入れていない。

アプリは `irodori-cpu serve <モデル>` を子プロセスとして起こし、その OpenAI 互換の API
（POST /v1/audio/speech）に文章を送って wav を受け取る。約束ごとは Windows と同じ:

- 起動時には何も載せない。Irodori 系のモデルで初めて生成するときに起こす
- 常駐するのは1モデルだけ。別のモデルが来たら、前のプロセスが消えたのを確かめてから、次を起こす
- 最後の生成から「常駐時間」だけ使われなければ、プロセスを終わらせてメモリを空ける
- プロセスが落ちていたら、次の生成のときに起こし直す

irodori-cpu の使い方は、v0.2.0 の docs/serve.md・docs/options.md とソースで確かめた:
serve は `--port 0` で空いているポートを選び、モデルを読み終えてから標準エラーに
`listening on 127.0.0.1:<ポート>` と書く。声は起動時に `--add-voice 名前=ファイル` で登録する。
"""
import hashlib
import io
import json
import os
import queue
import re
import secrets
import shutil
import subprocess
import time
import threading
import urllib.error
import urllib.request
import wave

import irodori
from irodori import IrodoriError

BIN_NAME = "irodori-cpu"
# 設定が空のときに探す場所（PATH の次）。install.sh の入れ先。ログイン時の自動起動（LaunchAgent）では
# PATH に ~/.local/bin が無いので、ここも見る
BIN_FALLBACKS = [os.path.join("~", ".local", "bin", BIN_NAME)]

# モデル欄に書く名前 → irodori-cpu のモデル名。名前は Windows と同じ5つを、そのまま受け付ける。
# irodori-cpu はどのモデルも int8 で計算する（その既定）ので、量子化の有無で分かれていた名前は
# 同じモデルになる: irodori-int8 は irodori と同じ v5-Small、irodori-mf-int8 は MeanFlow 版。
MODELS = {
    "irodori": "irodori-tts-v5",
    "irodori-pdd4": "irodori-tts-v5-pdd4",
    "irodori-pdd2": "irodori-tts-v5-pdd2",
    "irodori-int8": "irodori-tts-v5",
    "irodori-mf-int8": "irodori-tts-v5-mf",
}
HOST = "127.0.0.1"
VOICE_NAME = "tagvoice"  # serve に登録する声の名前
NO_VOICE = "none"  # 声をモデルに任せる（irodori-cpu の予約名）
VOICE_TIMEOUT = 5 * 60  # 参照音声から voice file を作るのを待つ秒数
# serve が1回のリクエストで受け付ける input は 4096 文字まで
REQUEST_CHARS = 4000
# 文と文の間に入れる無音（秒）。irodori-cpu が1回のリクエストの中で入れる長さに合わせる
GAP_SEC = 0.3
# 常駐中に、メモリの大きさを測り直す間隔（秒）
SIZE_INTERVAL = 10

_LISTEN_RE = re.compile(r"listening on \S*:(\d+)")
# 声をモデルに任せるときの文の切れ目。irodori-cpu と同じかそれより細かく切る（全角の句点などは
# いつでも、半角の . ! ? は後ろが空白か文末のとき）。閉じ括弧は前の文に付ける
_SENTENCE_RE = re.compile(r"""(?:[。｡．！？]+|[.!?]+(?=\s|$))[」』）)"'”’]*|\n+""")
_NO_PROXY = urllib.request.build_opener(urllib.request.ProxyHandler({}))

MESSAGES = {
    "cpu_unset": "irodori-cpu was not found (install it, or choose it in the Irodori-TTS section)",
    "cpu_missing_bin": "the irodori-cpu program chosen in the Irodori-TTS section was not found",
}


def find_binary(setting=""):
    """irodori-cpu の実行ファイル。設定があればそれだけを見る。無ければ PATH と ~/.local/bin。"""
    if setting:
        return setting if os.path.isfile(setting) else None
    found = shutil.which(BIN_NAME)
    if found:
        return found
    for candidate in BIN_FALLBACKS:
        path = os.path.expanduser(candidate)
        if os.path.isfile(path):
            return path
    return None


def split_sentences(text):
    """文章を1文ずつに分ける（声をモデルに任せるとき用。1回のリクエストに1文だけを送る）。"""
    out, start = [], 0
    for match in _SENTENCE_RE.finditer(text):
        out.append(text[start:match.end()])
        start = match.end()
    out.append(text[start:])
    out = [" ".join(s.split()) for s in out]
    return [s for s in out if irodori._SPEAKABLE_RE.search(s)]


def plan_requests(texts, has_voice):
    """読み上げる文のリストを、serve に送る input のリストにする。

    声が登録してあれば、serve が文に分けて同じ声で読むので、まとめて送る（長ければ分ける）。
    声をモデルに任せるときは、serve が複数の文を断る（文ごとに違う声になるため）ので、1文ずつ送る。
    """
    if not has_voice:
        return [s for text in texts for s in split_sentences(text)]
    out, current = [], ""
    for text in texts:
        if current and len(current) + 1 + len(text) > REQUEST_CHARS:
            out.append(current)
            current = ""
        current = f"{current} {text}" if current else text
    return out + [current] if current else out


def join_wavs(parts, out_path, gap_sec=GAP_SEC):
    """wav のバイト列を、間に短い無音を挟んでつなげて保存する。音声の秒数を返す。"""
    params, frames = None, []
    for part in parts:
        with wave.open(io.BytesIO(part), "rb") as w:
            fmt = (w.getnchannels(), w.getsampwidth(), w.getframerate())
            if params is None:
                params = fmt
            elif fmt != params:
                raise ValueError(f"irodori-cpu returned audio in two formats: {params} and {fmt}")
            if frames:
                frames.append(bytes(int(gap_sec * fmt[2]) * fmt[0] * fmt[1]))
            frames.append(w.readframes(w.getnframes()))
    if params is None:
        raise ValueError("no text")
    data = b"".join(frames)
    with wave.open(out_path, "wb") as w:
        w.setnchannels(params[0])
        w.setsampwidth(params[1])
        w.setframerate(params[2])
        w.writeframes(data)
    return len(data) / (params[0] * params[1] * params[2])


def process_rss(pid, run=subprocess.run):
    """プロセスが使っている実メモリ（RSS、バイト）。`ps` に聞く。分からなければ None。

    irodori-cpu は自分の大きさを知らせてこないので、アプリの側から測る。Windows には ps が無いので None。
    """
    try:
        done = run(["ps", "-o", "rss=", "-p", str(pid)], stdin=subprocess.DEVNULL, capture_output=True,
                   encoding="utf-8", errors="replace", timeout=5)
        return irodori.clean_bytes(int(done.stdout.strip()) * 1024) if done.returncode == 0 else None
    except (OSError, ValueError, subprocess.SubprocessError):
        return None


class _Server:
    """起こした `irodori-cpu serve` のプロセス1つ。"""

    def __init__(self, proc, model, ident, api_key, log_path=None):
        self.proc, self.model, self.ident, self.api_key = proc, model, ident, api_key
        self.port = None
        self.ready = queue.Queue()  # 待ち受けを始めたらポート番号、その前に出力が閉じたら None が入る
        self.tail = ""  # 標準エラーの最後の行（起動に失敗した理由が出る）
        self._log_path = log_path
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        """標準エラーを読み続ける（ログに残し、待ち受けの知らせを拾う）。読まないと、子が詰まる。"""
        log = None
        try:
            if self._log_path:
                log = open(self._log_path, "w", encoding="utf-8", errors="replace")
            for line in self.proc.stderr:
                if log:
                    log.write(line)
                    log.flush()
                if self.port is None:
                    match = _LISTEN_RE.search(line)
                    if match:
                        self.port = int(match.group(1))
                        self.ready.put(self.port)
                        continue
                if line.strip():
                    self.tail = line.strip()[:300]
        except (OSError, ValueError):
            pass
        finally:
            if log:
                log.close()
        self.ready.put(None)

    def end(self, timeout=irodori.WORKER_EXIT_TIMEOUT):
        """プロセスを終わらせ、終わったのを確かめる。確かめられたら True。"""
        for stop in (self.proc.terminate, self.proc.kill):
            try:
                stop()
                self.proc.wait(timeout=timeout)
                break
            except subprocess.TimeoutExpired:
                continue
            except OSError:
                pass
        if self.proc.poll() is None:
            return False
        try:
            self.proc.stderr.close()
        except (OSError, ValueError):
            pass
        return True


class IrodoriCpu(irodori.Irodori):
    """`irodori-cpu serve` を1つだけ持ち、頼まれたら生成する。使い方は irodori.Irodori と同じ。

    settings の irodori_cpu_bin は irodori-cpu の実行ファイル（空なら PATH と ~/.local/bin から探す）、
    irodori_ref_wav は声のファイル（.gguf の voice file か、そこから voice file を作る WAVE）、
    irodori_keep_min は常駐時間。プロセスを1つに保つ仕組み（_gen_lock / _spawn_lock / 解放の確認）は
    親クラスのものをそのまま使う。
    """

    BACKEND = "cpu"
    SIZE_KIND = "memory"  # 常駐サイズは、irodori-cpu のプロセスが使っている実メモリ（RSS）

    def __init__(self, settings, log=lambda _line: None, on_change=lambda: None, log_dir=None,
                 voice_dir=None, popen=subprocess.Popen, run=subprocess.run, opener=_NO_PROXY,
                 measure=process_rss):
        super().__init__(settings, log=log, on_change=on_change, log_dir=log_dir, popen=popen)
        self._voice_dir = voice_dir
        self._run = run
        self._opener = opener
        self._measure = measure  # measure(pid) → バイト数か None
        self._measured_at = 0.0

    # ---- 設定 ----
    def binary(self):
        return find_binary(self._value("irodori_cpu_bin"))

    def problem(self):
        """使えない理由のコード。使えるなら None。

        "cpu_unset": irodori-cpu が見つからない（場所も未設定） / "cpu_missing_bin": 選んだ場所に無い
        """
        if self.binary():
            return None
        return "cpu_missing_bin" if self._value("irodori_cpu_bin") else "cpu_unset"

    # ---- 生成 ----
    def _synthesize(self, model, texts, caption, out_wav):
        key = irodori.model_key(model)
        if key is None:
            raise IrodoriError(
                "unknown_model", f"unknown Irodori model {model!r} (use one of: {', '.join(MODELS)})")
        code = self.problem()
        if code:
            raise IrodoriError(code, MESSAGES[code])
        binary = self.binary()
        ref = self._value("irodori_ref_wav")
        if ref and not os.path.isfile(ref):
            raise IrodoriError("missing_ref", "the Irodori voice file was not found")
        # 声は起動時に登録するので、声のファイルが変わったら起こし直す
        ident = (binary, ref, os.path.getmtime(ref) if ref else None)
        with self._lock:
            worker = self._worker
        if worker is not None and worker.proc.poll() is not None:
            self._log(f"irodori-cpu: the server for {worker.model} had exited"
                      f" (code {worker.proc.returncode}); starting again")
            self._stop(None)
            worker = None
        if worker is not None and (worker.model != key or worker.ident != ident):
            self._stop(f"switching to {key}")  # 前のモデルを必ず降ろしてから、次を載せる
            worker = None
        load_sec = None
        if worker is None:
            voice = self._voice_file(binary, ref, MODELS[key])
            worker, load_sec = self._start(key, binary, voice, ident)
        t0 = time.monotonic()
        inputs = plan_requests(texts, bool(ref))
        parts = [self._speak(worker, MODELS[key], text, caption, bool(ref)) for text in inputs]
        join_wavs(parts, out_wav)
        gen_sec = time.monotonic() - t0
        self._measure_size(worker)
        self._log(f"irodori-cpu: generated with {key} in {gen_sec:.2f}s ({len(parts)} request(s))"
                  + (f" after loading for {load_sec:.2f}s" if load_sec is not None else " (resident)"))
        return {"load_sec": load_sec, "gen_sec": gen_sec}

    def _voice_file(self, binary, ref, upstream):
        """serve に登録する voice file。ref が .gguf ならそのまま。ほかは、そこから作る（1度だけ）。"""
        if not ref or ref.lower().endswith(".gguf"):
            return ref
        if not self._voice_dir:
            raise IrodoriError("voice_failed", "choose a .voice.gguf voice file for irodori-cpu")
        stat = os.stat(ref)
        digest = hashlib.sha256(f"{os.path.abspath(ref)}|{stat.st_mtime_ns}|{stat.st_size}".encode()).hexdigest()
        out = os.path.join(self._voice_dir, digest[:16] + ".voice.gguf")
        if os.path.isfile(out):
            return out
        os.makedirs(self._voice_dir, exist_ok=True)
        self._log("irodori-cpu: making a voice file from the reference audio")
        try:
            done = self._run([binary, "voice", "--model", upstream, ref, out], stdin=subprocess.DEVNULL,
                             capture_output=True, encoding="utf-8", errors="replace",
                             timeout=VOICE_TIMEOUT, **irodori.NO_WINDOW)
        except (OSError, subprocess.SubprocessError) as e:
            raise IrodoriError("voice_failed", f"irodori-cpu could not make a voice file: {type(e).__name__}") from None
        if done.returncode != 0 or not os.path.isfile(out):
            reason = (done.stderr or "").strip().splitlines()[-1:] or ["no output"]
            raise IrodoriError("voice_failed", "irodori-cpu could not make a voice file from the reference audio"
                                               f" (use a WAVE file of up to 120 s, or a .voice.gguf): {reason[0][:200]}")
        return out

    def _start(self, key, binary, voice, ident):
        cmd = [binary, "serve", MODELS[key], "--host", HOST, "--port", "0"]
        if voice:
            cmd += ["--add-voice", f"{VOICE_NAME}={voice}"]
        # このアプリだけが使えるように、起動のたびに作る合言葉を付ける（serve は既定では認証しない）
        api_key = secrets.token_urlsafe(24)
        t0 = time.monotonic()
        with self._spawn_lock:  # 終わらせている途中のプロセスがあれば、消えるまでここで待つ
            with self._lock:
                closed, current = self._closed, self._worker
            if closed:
                raise IrodoriError("closed", "the app is exiting")
            if current is not None or not self._reap():
                # 前のモデルがメモリに残っているかもしれない間は、次を載せない
                raise IrodoriError("busy", "the previous irodori-cpu server has not exited yet;"
                                           " not loading another model")
            log_path = None
            if self._log_dir:  # serve の出力。起動のたびに書き直す
                os.makedirs(self._log_dir, exist_ok=True)
                log_path = os.path.join(self._log_dir, "irodori-cpu.log")
            try:
                proc = self._popen(cmd, stdin=subprocess.DEVNULL, stdout=subprocess.DEVNULL,
                                   stderr=subprocess.PIPE, encoding="utf-8", errors="replace",
                                   env={**os.environ, "IRODORI_CPU_API_KEY": api_key}, **irodori.NO_WINDOW)
            except OSError as e:
                raise IrodoriError("load_failed", f"irodori-cpu could not be started: {type(e).__name__}: {e}") from None
            worker = _Server(proc, key, ident, api_key, log_path)
            with self._lock:
                self._worker = worker
                self.state, self.model = "loading", key
        self._log(f"irodori-cpu: loading {key} ({MODELS[key]})")
        self._on_change()
        try:
            port = worker.ready.get(timeout=irodori.LOAD_TIMEOUT)
        except queue.Empty:
            raise IrodoriError("timeout", f"irodori-cpu did not start in {irodori.LOAD_TIMEOUT}s") from None
        with self._lock:
            released = self._worker is not worker
        if released:  # ロード中に解放された
            raise IrodoriError("released", "Irodori was released while loading")
        if port is None:
            raise IrodoriError("load_failed", f"irodori-cpu could not load {key}: {worker.tail or 'it exited'}"
                                              " (see logs/irodori-cpu.log)")
        load_sec = time.monotonic() - t0
        with self._lock:
            if self._worker is not worker:
                raise IrodoriError("released", "Irodori was released while loading")
            self.state = "resident"
        self._log(f"irodori-cpu: {key} loaded in {load_sec:.2f}s")
        self._on_change()
        self._measure_size(worker)
        return worker, load_sec

    # ---- 常駐サイズ ----
    def _measure_size(self, worker):
        """serve のプロセスの実メモリを測って覚える。測れなければ「分からない」のままにする。"""
        self._measured_at = time.monotonic()
        try:
            size = self._measure(worker.proc.pid)
        except Exception:  # 測れないだけで、生成は止めない
            size = None
        self._set_size(worker, size)

    def tick(self):
        """親クラスの見回りに加えて、常駐中はときどきメモリを測り直す。"""
        super().tick()
        if time.monotonic() - self._measured_at < SIZE_INTERVAL:
            return
        if not self._gen_lock.acquire(blocking=False):
            return  # ロード中・生成中（終わったときに測る）
        try:
            with self._lock:
                worker = self._worker if self.state == "resident" else None
            if worker is not None:
                self._measure_size(worker)
        finally:
            self._gen_lock.release()

    def _speak(self, worker, upstream, text, caption, has_voice):
        """1回のリクエスト。wav のバイト列を返す。だめなら IrodoriError。"""
        body = {"model": upstream, "input": text, "voice": VOICE_NAME if has_voice else NO_VOICE,
                "response_format": "wav"}
        if caption:
            body["instructions"] = caption
        request = urllib.request.Request(
            f"http://{HOST}:{worker.port}/v1/audio/speech", data=json.dumps(body).encode("utf-8"),
            headers={"Content-Type": "application/json", "Authorization": "Bearer " + worker.api_key},
            method="POST")
        try:
            with self._opener.open(request, timeout=irodori.GEN_TIMEOUT) as response:
                audio = response.read()
        except urllib.error.HTTPError as e:
            raise self._refusal(e, has_voice) from None
        except (OSError, ValueError) as e:  # つながらない・途中で切れた（解放された、または落ちた）
            raise IrodoriError("exited", "the irodori-cpu server stopped (released, or it crashed:"
                                         f" see logs/irodori-cpu.log): {type(e).__name__}") from None
        if not audio:
            raise IrodoriError("failed", "irodori-cpu returned no audio")
        return audio

    @staticmethod
    def _refusal(error, has_voice):
        """serve が断った理由（{"error": {"message", "param", "code"}}）を、IrodoriError にする。"""
        try:
            detail = json.loads(error.read().decode("utf-8", "replace"))["error"]
            message, param = str(detail.get("message"))[:300], detail.get("param")
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            message, param = "", None
        if param == "voice" and not has_voice:
            return IrodoriError("need_voice", "irodori-cpu needs a voice file to read this text in one voice:"
                                              " choose one in the Irodori-TTS section")
        return IrodoriError("failed", f"irodori-cpu refused the request (HTTP {error.code}): {message}")
