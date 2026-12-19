"""Irodori-TTS（この PC の中で動く音声合成）をつなぐ部分。

Irodori-TTS は別に入れておくもので、このアプリには含まれない。入っていなくても、Fish Audio 側は
今までどおり動く。推論は Irodori-TTS 側の Python（その .venv）で動く別プロセス
（irodori_worker.py）に任せ、ここではその起動・常駐・解放と、文章の下ごしらえをする。

- 起動時には何も載せない。Irodori 系のモデルで初めて生成するときにロードする
- 常駐するのは1パターンだけ。別のパターンが来たら、前のプロセスが消えたのを確かめてから、次を起こす
  （2つのモデルが同時に VRAM に載ることは無い）
- 最後の生成から「常駐時間」だけ使われなければ、プロセスを終わらせて VRAM を空ける
- プロセスが落ちていたら、次の生成のときに起動し直す
"""
import atexit
import json
import os
import queue
import re
import subprocess
import sys
import threading
import time

import i18n

BASE = os.path.dirname(os.path.abspath(__file__))
WORKER = os.path.join(BASE, "irodori_worker.py")

# モデル欄に書く名前 → 読み込むチェックポイント（Hugging Face のリポジトリ名。/ の3つ目はサブフォルダ）と、
# DeNA の蒸留版（PDD）のステップ数。
MODELS = {
    "irodori": {"checkpoint": "Aratako/Irodori-TTS-v5-Small", "pdd_steps": 0},
    "irodori-pdd4": {"checkpoint": "dena-ai/Irodori-TTS-v5-Small-PDD-4step", "pdd_steps": 4},
    "irodori-pdd2": {"checkpoint": "dena-ai/Irodori-TTS-v5-Small-PDD-2step", "pdd_steps": 2},
    # int8 に量子化した重み。常駐する VRAM が半分ほどで済む
    # 元モデルの公式の量子化版
    "irodori-int8": {"checkpoint": "Aratako/Irodori-TTS-v5-Small-Quantized/int8-weight-only", "pdd_steps": 0},
    # MeanFlow 版（4ステップ）を第三者が量子化したもの（公式ではない。MIT ライセンス）
    "irodori-mf-int8": {"checkpoint": "awepo/Irodori-TTS-v5-Small-MF-Quantized/int8-weight-only", "pdd_steps": 0},
}
# 計算の精度。どのモデルも bfloat16 で動かす（量子化版では、量子化していない層の精度）。
# fp32 より VRAM が1GB ほど少なく、速さは変わらない
PRECISION = "bf16"
PREFIX = "irodori"

# 常駐時間（分）。0 は常駐しない（毎回ロードして、終わったら解放）、-1 はずっと。
KEEP_NEVER, KEEP_FOREVER = 0, -1
KEEP_CHOICES = [KEEP_NEVER, 5, 10, 30, 60, KEEP_FOREVER]
KEEP_DEFAULT = 10
KEEP_MAX = 24 * 60

# 初回は Hugging Face からモデルを落とすことがあるので、ロードは長めに待つ
LOAD_TIMEOUT = 15 * 60
GEN_TIMEOUT = 5 * 60
# 終わらせたプロセスが消えるのを待つ秒数。消えたのを確かめるまで、次のモデルは載せない
WORKER_EXIT_TIMEOUT = 10

# ---- 文章の下ごしらえ（感情タグ → style caption） ----
# タグが無いときの読み方と、タグがあるときに後ろへ足す一言
PLAIN_CAPTION = "落ち着いた声で、素直で自然な読み方で"
EMOTION_SUFFIX = "感情をたっぷり込めて"
CAPTION_TAGS_MAX = 6
# 山括弧の囲みタグ（Fish Audio 向け）を、読み方の言葉に直す
WRAP_CAPTIONS = {"soft": "やわらかく", "slow": "ゆっくり", "whisper": "ささやくように"}
# 1回の合成に渡す文字数の目安。Irodori は長い文章を1回で作れないので、文の切れ目で分ける
CHUNK_CHARS = 120

_MD_LINK_RE = re.compile(r"\[([^\[\]\n]+)\]\([^)\n]*\)")
_BRACKET_RE = re.compile(r"\[([^\[\]\n]{1,40})\]")
_ANGLE_RE = re.compile(r"<\|?/?([A-Za-z_][A-Za-z0-9_-]{0,30})\|?>")
_SENTENCE_RE = re.compile(r"[^。！？!?\n]+[。！？!?\n]*|[。！？!?\n]+")
_SPEAKABLE_RE = re.compile(r"\w")


def is_irodori(model):
    """モデル名が Irodori 系か。知らないパターン（irodori-xxx）も Fish には送らず、こちらで断る。"""
    return isinstance(model, str) and model.strip().lower().startswith(PREFIX)


def model_key(model):
    """MODELS のキー。Irodori 系でない・知らないパターンなら None。"""
    key = model.strip().lower() if isinstance(model, str) else ""
    return key if key in MODELS else None


def clean_bytes(value):
    """メモリの大きさ（バイト）として使える値なら int、そうでなければ None。"""
    if isinstance(value, bool) or not isinstance(value, (int, float)) or value <= 0:
        return None
    return int(value)


def gib(size):
    """バイト数を GiB の表示（小数2桁。例: "3.20"）にする。"""
    return f"{size / 2 ** 30:.2f}"


def clean_keep_minutes(value):
    """settings.json の常駐時間を整える。読めなければ None（既定を使う）。"""
    if isinstance(value, bool) or not isinstance(value, (int, float)):
        return None
    if value < 0:
        return KEEP_FOREVER
    value = min(KEEP_MAX, value)
    return int(value) if float(value).is_integer() else float(value)


def _english_tags():
    """英語の演技タグ → 日本語の言い方（i18n の挿入ボタンの一覧を対にして作る）。"""
    ja, en = i18n.ACTING_TAGS["ja"], i18n.ACTING_TAGS["en"]
    return {e.strip("[]").lower(): j.strip("[]") for j, e in zip(ja, en)}


def style_caption(tags):
    """演技タグの中身のリストから style caption を作る。タグが無ければ素直な読み方。"""
    if not tags:
        return PLAIN_CAPTION
    return "、".join(list(tags)[:CAPTION_TAGS_MAX] + [EMOTION_SUFFIX])


def split_text(text, limit=CHUNK_CHARS):
    """長い文章を、文の切れ目で limit 文字までのかたまりに分ける。"""
    pieces = []
    for sentence in _SENTENCE_RE.findall(text):
        while len(sentence) > limit:  # 1文が長すぎる: 読点か空白で、無ければ文字数で切る
            cut = max(sentence.rfind(c, 0, limit) for c in "、,， ") + 1 or limit
            pieces.append(sentence[:cut])
            sentence = sentence[cut:]
        pieces.append(sentence)
    chunks, current = [], ""
    for piece in pieces:
        if current and len(current) + len(piece) > limit:
            chunks.append(current)
            current = ""
        current += piece
    chunks.append(current)
    chunks = [" ".join(c.split()) for c in chunks]
    return [c for c in chunks if _SPEAKABLE_RE.search(c)]


def prepare(text, clean=None):
    """届いた文章を、Irodori に渡す (読み上げる文のリスト, style caption) にする。

    Fish Audio 向けのタグ（[明るく] や <whisper>…</whisper>）は本文から外し、読み方の指示
    （style caption）に回す。本文に残ると、そのまま読み上げられてしまうため。
    clean には engine.clean_for_speech を渡す（URL・絵文字・Markdown の飾りを落とす）。
    読み上げる文字が残らなければ、リストは空になる。
    """
    text = _MD_LINK_RE.sub(r"\1", text)  # [表示](URL) は、表示の文字だけを読む
    if clean:
        text = clean(text)
    english = _english_tags()
    tags = []

    def note(tag):
        tag = " ".join(tag.split())
        tag = english.get(tag.lower(), tag)
        if tag and tag not in tags:
            tags.append(tag)

    def bracket(match):
        note(match.group(1))
        return " "

    def angle(match):
        if not match.group(0).startswith(("</", "<|")):
            note(WRAP_CAPTIONS.get(match.group(1).lower(), ""))
        return " "

    text = _BRACKET_RE.sub(bracket, text)
    text = _ANGLE_RE.sub(angle, text)
    return split_text(text), style_caption(tags)


# ---- 常駐プロセスの管理 ----
class IrodoriError(RuntimeError):
    """Irodori で生成できなかった理由。code は画面の表示（i18n の irodori.problem.<code>）に使う。"""

    def __init__(self, code, message):
        super().__init__(message)
        self.code = code


PROBLEM_CODES = ("unset", "missing_dir", "missing_python", "missing_worker")
# macOS（irodori_cpu.py）のもの: irodori-cpu が見つからない / 選んだ場所に無い
CPU_PROBLEM_CODES = ("cpu_unset", "cpu_missing_bin")
# 始める前に断る理由。これで失敗しても、常駐中のものには触らない
CONFIG_CODES = PROBLEM_CODES + CPU_PROBLEM_CODES + ("unknown_model", "missing_ref", "voice_failed", "need_voice")
NO_WINDOW = {"creationflags": subprocess.CREATE_NO_WINDOW} if sys.platform == "win32" else {}
PYTHON_CANDIDATES = [
    os.path.join(".venv", "Scripts", "python.exe"), os.path.join(".venv", "bin", "python"),
    os.path.join("venv", "Scripts", "python.exe"), os.path.join("venv", "bin", "python"),
]


def find_python(folder):
    """Irodori-TTS のフォルダの中の、仮想環境の Python。無ければ None。"""
    for candidate in PYTHON_CANDIDATES:
        path = os.path.join(folder, candidate)
        if os.path.isfile(path):
            return path
    return None


class _RealProcess:
    """推論プロセスの本体を、確実に終わらせるための取っ手。

    Windows の仮想環境の python.exe は、本物の Python を子として起こすだけの入り口で、GPU のメモリを
    持つのは子のほう。入り口を止めただけでは「本体が終わった」とは言えないので、ワーカーが起動直後に
    知らせてくる本体の PID を、ここで直接つかんでおく。
    """

    def __init__(self, pid):
        self.pid = pid
        self._handle = None
        if sys.platform == "win32":
            import ctypes

            self._k32 = ctypes.WinDLL("kernel32", use_last_error=True)
            self._k32.OpenProcess.restype = ctypes.c_void_p
            self._k32.TerminateProcess.argtypes = [ctypes.c_void_p, ctypes.c_uint]
            self._k32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
            self._k32.CloseHandle.argtypes = [ctypes.c_void_p]
            # SYNCHRONIZE | PROCESS_TERMINATE。開けなければ、もう終わっている
            self._handle = self._k32.OpenProcess(0x00100001, False, pid)

    def _gone(self, wait_ms=0):
        if sys.platform == "win32":
            return not self._handle or self._k32.WaitForSingleObject(self._handle, wait_ms) == 0
        try:
            os.kill(self.pid, 0)
        except ProcessLookupError:
            return True
        except OSError:
            pass
        return False

    def end(self, timeout):
        """止めて、終わるまで待つ。終わったら True。"""
        if sys.platform == "win32":
            if not self._handle:
                return True
            self._k32.TerminateProcess(self._handle, 1)
            if not self._gone(int(timeout * 1000)):
                return False
            self._k32.CloseHandle(self._handle)
            self._handle = None
            return True
        deadline = time.monotonic() + timeout
        while not self._gone():
            try:
                os.kill(self.pid, 9)
            except OSError:
                pass
            if time.monotonic() >= deadline:
                return False
            time.sleep(0.05)
        return True


class _Worker:
    """起動した推論プロセス1つ（入り口のプロセスと、その本体）。"""

    def __init__(self, proc, model, folder):
        self.proc, self.model, self.folder = proc, model, folder
        self.lines = queue.Queue()  # ワーカーの返事（1行ずつ）。出力が閉じると None が入る
        self.real = None  # 本体の取っ手（_RealProcess）。本体の PID が届いたら入る
        self._known = threading.Event()  # 本体の PID が届いた、または出力が閉じた
        threading.Thread(target=self._read, daemon=True).start()

    def _read(self):
        try:
            for line in self.proc.stdout:
                if not self._known.is_set():
                    try:
                        message = json.loads(line)
                    except ValueError:
                        message = None
                    if isinstance(message, dict) and message.get("event") == "started":
                        if isinstance(message.get("pid"), int) and message["pid"] != self.proc.pid:
                            self.real = _RealProcess(message["pid"])
                        self._known.set()
                self.lines.put(line)
        except (OSError, ValueError):
            pass
        self._known.set()
        self.lines.put(None)

    def end(self, timeout=WORKER_EXIT_TIMEOUT):
        """プロセスを終わらせ、本体まで終わったのを確かめる。確かめられたら True。"""
        for close in (self.proc.stdin.close, self.proc.kill):
            try:
                close()
            except (OSError, ValueError):
                pass
        # 起動した直後で本体の PID がまだ届いていなければ、届く（か、出力が閉じる）まで少し待つ
        self._known.wait(timeout)
        gone = self.real.end(timeout) if self.real else True
        try:
            self.proc.wait(timeout=timeout)
        except subprocess.TimeoutExpired:
            gone = False
        if gone:
            try:
                self.proc.stdout.close()
            except (OSError, ValueError):
                pass
        return gone and self._known.is_set()


class Irodori:
    """Irodori の推論プロセスを1つだけ持ち、頼まれたら生成する。

    settings は、今の設定（irodori_dir / irodori_ref_wav / irodori_keep_min の入った dict）を返す
    関数。log(文字列) はログ、on_change() は状態が変わったことの知らせ（画面の表示用）。

    守ること: 推論プロセス（= VRAM に載ったモデル）は、どの瞬間も多くて1つ。
    - ロードと生成は _gen_lock で1つずつ
    - プロセスを起こす・終わらせるのは _spawn_lock の中だけ。終わらせるときは、本体のプロセスが
      消えたのを確かめるまで鍵を持ち続けるので、前のモデルが残っている間に次は起こせない
    - 終わったのを確かめられなかったプロセスがある間は、次を起こさない（生成は失敗にする）
    """

    BACKEND = "torch"  # 画面が欄と説明を選ぶのに使う（irodori_cpu.IrodoriCpu は "cpu"）
    # 常駐サイズが何の大きさか。"vram": 推論プロセスの PyTorch が GPU に確保しているメモリ
    SIZE_KIND = "vram"

    def __init__(self, settings, log=lambda _line: None, on_change=lambda: None,
                 log_dir=None, worker=WORKER, popen=subprocess.Popen):
        self._settings = settings
        self._log = log
        self._on_change = on_change
        self._log_dir = log_dir
        self._worker_path = worker
        self._popen = popen
        self._gen_lock = threading.Lock()  # ロードと生成は1つずつ
        self._spawn_lock = threading.Lock()  # プロセスを起こす・終わらせるのは1つずつ
        self._lock = threading.Lock()  # 下の状態を守る
        self._worker = None  # 今の推論プロセス（_Worker）
        self._lingering = []  # 終わったのを確かめられなかったプロセス
        self._closed = False  # アプリの終了が始まった（もう起こさない）
        self.state = "unloaded"  # "unloaded" / "loading" / "resident"
        self.model = None  # ロード中・常駐中のパターン名
        self.last_error = ""  # 直前の失敗（成功すると消える）
        self._size = None  # 常駐サイズ（バイト）。分からなければ None
        self._last_used = time.monotonic()
        self._seq = 0
        atexit.register(self.shutdown)

    # ---- 設定 ----
    def _value(self, key):
        value = self._settings().get(key)
        return value.strip() if isinstance(value, str) else ""

    def keep_minutes(self):
        keep = clean_keep_minutes(self._settings().get("irodori_keep_min"))
        return KEEP_DEFAULT if keep is None else keep

    def problem(self):
        """使えない理由のコード。使えるなら None。

        "unset": Irodori の場所が未設定 / "missing_dir": その場所が無い /
        "missing_python": その中に仮想環境の Python が無い / "missing_worker": アプリ側の部品が無い
        """
        folder = self._value("irodori_dir")
        if not folder:
            return "unset"
        if not os.path.isdir(folder):
            return "missing_dir"
        if not find_python(folder):
            return "missing_python"
        if not os.path.isfile(self._worker_path):
            return "missing_worker"
        return None

    def voice_name(self):
        """履歴の「声」に残す名前: 参照音声のファイル名。指定が無ければ空（モデル任せの声）。"""
        return os.path.basename(self._value("irodori_ref_wav"))

    def status(self):
        """(状態, パターン名)。"""
        with self._lock:
            return self.state, self.model

    def resident_size(self):
        """常駐中のモデルの大きさ {"bytes": バイト数, "kind": SIZE_KIND}。常駐していない・分からないなら None。

        Windows では、推論プロセスがロードの直後と生成のたびに知らせてくる値（そのプロセスの PyTorch が
        GPU に確保しているメモリ）。測れた値だけを返し、推測の数字は作らない。
        """
        with self._lock:
            if self.state != "resident" or self._size is None:
                return None
            return {"bytes": self._size, "kind": self.SIZE_KIND}

    def _set_size(self, worker, value):
        """常駐サイズを覚える（worker がいまの常駐プロセスのときだけ）。変わったら画面に知らせる。"""
        value = clean_bytes(value)
        with self._lock:
            if self._worker is not worker or value == self._size:
                return
            self._size = value
        self._on_change()

    def worker_count(self):
        """生きている（終わったのを確かめられていない）推論プロセスの数。0 か 1 のはず。"""
        with self._lock:
            return (self._worker is not None) + len(self._lingering)

    # ---- 生成 ----
    def synthesize(self, model, texts, caption, out_wav):
        """texts（文のリスト）を caption の読み方で合成して、out_wav に wav で保存する。

        戻り値は {"load_sec": ロードした秒数（常駐していたら None）, "gen_sec": 合成の秒数}。
        だめなら IrodoriError。
        """
        with self._gen_lock:
            try:
                info = self._synthesize(model, texts, caption, out_wav)
            except IrodoriError as e:
                # 設定や名前の間違いで始める前に断ったときは、常駐中のものには触らない
                self._fail(str(e), stop=e.code not in CONFIG_CODES)
                raise
            except Exception as e:
                self._fail(f"{type(e).__name__}: {e}", stop=True)
                raise IrodoriError("failed", f"Irodori: {type(e).__name__}: {e}") from None
            with self._lock:
                self.last_error = ""
                self._last_used = time.monotonic()
            if self.keep_minutes() == KEEP_NEVER:
                self._stop("not kept resident")
            else:
                self._on_change()
            return info

    def _fail(self, message, stop):
        if stop:
            self._stop(None)
        with self._lock:
            self.last_error = message
        self._on_change()

    def _synthesize(self, model, texts, caption, out_wav):
        key = model_key(model)
        if key is None:
            raise IrodoriError(
                "unknown_model", f"unknown Irodori model {model!r} (use one of: {', '.join(MODELS)})")
        code = self.problem()
        if code:
            raise IrodoriError(code, {
                "unset": "Irodori-TTS folder is not set (choose it in the Irodori-TTS section)",
                "missing_dir": "Irodori-TTS folder was not found: check the Irodori-TTS section",
                "missing_python": "no virtual environment (.venv) was found in the Irodori-TTS folder",
                "missing_worker": "irodori_worker.py is missing from the app folder",
            }[code])
        ref = self._value("irodori_ref_wav")
        if ref and not os.path.isfile(ref):
            raise IrodoriError("missing_ref", "the Irodori reference audio file was not found")
        folder = self._value("irodori_dir")
        with self._lock:
            worker = self._worker
        if worker is not None and worker.proc.poll() is not None:
            self._log(f"irodori: worker for {worker.model} had exited"
                      f" (code {worker.proc.returncode}); starting again")
            self._stop(None)
            worker = None
        if worker is not None and (worker.model != key or worker.folder != folder):
            self._stop(f"switching to {key}")  # 前のモデルを必ず降ろしてから、次を載せる
            worker = None
        load_sec = None
        if worker is None:
            worker, load_sec = self._start(key, folder)
        t0 = time.monotonic()
        with self._lock:
            self._seq += 1
            req_id = self._seq
        reply = self._ask(worker, {"id": req_id, "texts": texts, "caption": caption, "ref_wav": ref,
                                   "out": out_wav}, GEN_TIMEOUT)
        if not reply.get("ok"):
            raise IrodoriError("failed", f"Irodori generation failed: {reply.get('error')}")
        self._set_size(worker, reply.get("vram_bytes"))
        gen_sec = time.monotonic() - t0
        self._log(f"irodori: generated with {key} in {gen_sec:.2f}s"
                  + (f" after loading for {load_sec:.2f}s" if load_sec is not None else " (resident)"))
        return {"load_sec": load_sec, "gen_sec": gen_sec}

    def _reap(self):
        """終わったのを確かめられなかったプロセスを、もう一度終わらせる。全部消えたら True。

        _spawn_lock を持って呼ぶ。
        """
        with self._lock:
            lingering = list(self._lingering)
        for worker in lingering:
            if worker.end():
                with self._lock:
                    self._lingering.remove(worker)
                self._log(f"irodori: the worker for {worker.model} has now exited")
        with self._lock:
            return not self._lingering

    def _start(self, key, folder):
        spec = MODELS[key]
        cmd = [find_python(folder), "-I", "-X", "utf8", "-u", self._worker_path, "--repo", folder,
               "--checkpoint", spec["checkpoint"], "--pdd-steps", str(spec["pdd_steps"]),
               "--precision", spec.get("precision", PRECISION), "--parent-pid", str(os.getpid())]
        t0 = time.monotonic()
        with self._spawn_lock:  # 終わらせている途中のプロセスがあれば、消えるまでここで待つ
            with self._lock:
                closed, current = self._closed, self._worker
            if closed:
                raise IrodoriError("closed", "the app is exiting")
            if current is not None or not self._reap():
                # 前のモデルが VRAM に残っているかもしれない間は、次を載せない
                raise IrodoriError("busy", "the previous Irodori worker has not exited yet;"
                                           " not loading another model")
            err = subprocess.DEVNULL
            if self._log_dir:  # ワーカーとライブラリの出力。起動のたびに書き直す
                os.makedirs(self._log_dir, exist_ok=True)
                err = open(os.path.join(self._log_dir, "irodori-worker.log"), "w",
                           encoding="utf-8", errors="replace")
            try:
                proc = self._popen(cmd, stdin=subprocess.PIPE, stdout=subprocess.PIPE, stderr=err,
                                   cwd=folder, encoding="utf-8", errors="replace", **NO_WINDOW)
            finally:
                if err is not subprocess.DEVNULL:
                    err.close()  # 子プロセスが自分の分を持っている
            worker = _Worker(proc, key, folder)
            with self._lock:
                self._worker = worker
                self.state, self.model = "loading", key
        self._log(f"irodori: loading {key}")
        self._on_change()
        reply = self._wait(worker.lines, LOAD_TIMEOUT)
        if reply.get("event") == "started":  # 本体の PID の知らせ（_Worker が受け取り済み）
            reply = self._wait(worker.lines, LOAD_TIMEOUT)
        if reply.get("event") != "ready":
            raise IrodoriError("load_failed", f"Irodori could not load {key}: {reply.get('error')}"
                                              " (see logs/irodori-worker.log)")
        load_sec = time.monotonic() - t0
        with self._lock:
            if self._worker is not worker:  # ロード中に解放された
                raise IrodoriError("released", "Irodori was released while loading")
            self.state = "resident"
            self._size = clean_bytes(reply.get("vram_bytes"))
        self._log(f"irodori: {key} loaded in {load_sec:.2f}s")
        self._on_change()
        return worker, load_sec

    def _ask(self, worker, request, timeout):
        try:
            worker.proc.stdin.write(json.dumps(request) + "\n")
            worker.proc.stdin.flush()
        except (OSError, ValueError):
            raise IrodoriError("exited", "the Irodori worker stopped (released, or it crashed:"
                                         " see logs/irodori-worker.log)") from None
        while True:
            reply = self._wait(worker.lines, timeout)
            if reply.get("id") == request["id"]:
                return reply

    @staticmethod
    def _wait(lines, timeout):
        """ワーカーの次の返事（JSON の1行）。終わっていた・時間切れなら IrodoriError。"""
        deadline = time.monotonic() + timeout
        while True:
            try:
                line = lines.get(timeout=max(0.0, deadline - time.monotonic()))
            except queue.Empty:
                raise IrodoriError("timeout", f"the Irodori worker did not answer in {timeout}s") from None
            if line is None:
                raise IrodoriError("exited", "the Irodori worker stopped (released, or it crashed:"
                                             " see logs/irodori-worker.log)")
            try:
                reply = json.loads(line)
            except ValueError:
                continue  # ライブラリが紛れ込ませた出力は読み飛ばす
            if isinstance(reply, dict):
                return reply

    # ---- 解放 ----
    def _stop(self, reason, closing=False):
        """プロセスを終わらせて「未ロード」に戻す。reason があればログに残す。動いていたら True。

        本体のプロセスが消えたのを確かめてから戻る。その間は _spawn_lock を持っているので、
        別のスレッドが次のモデルを載せ始めることはない。
        """
        with self._spawn_lock:
            with self._lock:
                worker = self._worker
                self._worker = None
                self.state, self.model = "unloaded", None
                self._size = None
                self._closed = self._closed or closing
            if worker is None:
                if closing:
                    self._reap()
                return False
            if not worker.end():
                with self._lock:
                    self._lingering.append(worker)
                self._log(f"irodori: the worker for {worker.model} did not exit within"
                          f" {WORKER_EXIT_TIMEOUT}s; no other model is loaded until it does")
            elif reason:
                self._log(f"irodori: released {worker.model} ({reason})")
        self._on_change()
        return True

    def release(self, reason="manual"):
        """今すぐ解放する（画面の「解放」ボタン）。生成の途中なら、その1件は失敗になる。"""
        return self._stop(reason)

    def tick(self):
        """ときどき呼ぶ。常駐時間を過ぎていたら解放し、プロセスが落ちていたら表示を直す。"""
        if not self._gen_lock.acquire(blocking=False):
            return  # ロード中・生成中
        try:
            with self._lock:
                worker, idle = self._worker, time.monotonic() - self._last_used
            if worker is None:
                return
            if worker.proc.poll() is not None:
                self._log(f"irodori: the worker exited unexpectedly (code {worker.proc.returncode})")
                self._stop(None)
                return
            keep = self.keep_minutes()
            if keep != KEEP_FOREVER and idle >= keep * 60:
                self._stop(f"idle for {idle / 60:.2f} min")
        finally:
            self._gen_lock.release()

    def shutdown(self):
        """アプリの終了時。常駐プロセスを必ず終わらせる。このあとは、もう起こさない。"""
        self._stop("app exit", closing=True)


def create(settings, platform=sys.platform, **options):
    """その OS 用の管理役を作る。macOS は irodori-cpu（irodori_cpu.py）、ほかは今までどおり。

    irodori-cpu には Windows 版が無く、Windows には GPU で動く今の経路があるので、OS で分ける。
    """
    if platform == "darwin":
        import irodori_cpu  # irodori_cpu はこのファイルを読み込むので、ここで読む

        return irodori_cpu.IrodoriCpu(settings, **options)
    options.pop("voice_dir", None)  # irodori-cpu 用の置き場
    return Irodori(settings, **options)
