"""irodori-cpu（macOS の Irodori の経路）のつなぎ込みのテスト。

本物の irodori-cpu もモデルも使わない。`irodori-cpu serve` と `irodori-cpu voice` は、同じ約束で
返事だけする偽物のスクリプトに差し替える（本物と同じく、待ち受けを始めたら標準エラーに
`listening on 127.0.0.1:<ポート>` と書き、POST /v1/audio/speech に wav を返す）。音は出ない。
どの OS でも動く。
"""
import io
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import unittest
import wave
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import yomiage_tagvoice as appmod  # noqa: E402
import engine as eng  # noqa: E402
import i18n  # noqa: E402
import irodori  # noqa: E402
import irodori_cpu  # noqa: E402

FAKE_CPU = r'''
import http.server, io, json, os, sys, time, wave
args = sys.argv[1:]
here = os.path.dirname(os.path.abspath(__file__))

def note(name, value):
    with open(os.path.join(here, name), "a", encoding="utf-8") as f:
        f.write(json.dumps(value, ensure_ascii=False) + "\n")

if args[0] == "voice":
    note("voice.log", args)
    if "BAD" in args[-2]:
        print("error: not a WAVE file", file=sys.stderr)
        sys.exit(1)
    with open(args[-1], "wb") as f:
        f.write(b"voice")
    sys.exit(0)

note("pids.log", os.getpid())
note("starts.log", args)
if os.path.exists(os.path.join(here, "slow-load")):
    time.sleep(1.5)
if os.path.exists(os.path.join(here, "fail-load")):
    print("error: cannot read the model file", file=sys.stderr)
    sys.exit(1)
key = os.environ.get("IRODORI_CPU_API_KEY", "")
voices = {"none"}
for i, a in enumerate(args):
    if a == "--add-voice":
        voices.add(args[i + 1].split("=", 1)[0])

def tone(seconds):
    out = io.BytesIO()
    with wave.open(out, "wb") as w:
        w.setnchannels(1)
        w.setsampwidth(2)
        w.setframerate(48000)
        w.writeframes(b"\x01\x00" * int(48000 * seconds))
    return out.getvalue()

class Handler(http.server.BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def refuse(self, status, message, param):
        body = json.dumps({"error": {"message": message, "type": "invalid_request_error",
                                     "param": param, "code": "invalid_argument"}}).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        note("requests.log", {"path": self.path, "auth": self.headers.get("Authorization") == "Bearer " + key,
                              "key": bool(key), "body": body})
        if self.headers.get("Authorization") != "Bearer " + key:
            return self.refuse(401, "Give the API key", None)
        if "CRASH" in body["input"]:
            os._exit(3)
        if "ERROR" in body["input"]:
            return self.refuse(400, "input is bad", "input")
        if body["voice"] not in voices:
            return self.refuse(400, "Unknown voice; choose a registered name or none", "voice")
        if body["voice"] == "none" and body["input"].count("。") > 1:
            return self.refuse(400, "the text takes several requests; give a voice", "voice")
        audio = tone(0.1)
        self.send_response(200)
        self.send_header("Content-Type", "audio/wav")
        self.send_header("Content-Length", str(len(audio)))
        self.end_headers()
        self.wfile.write(audio)

server = http.server.HTTPServer(("127.0.0.1", 0), Handler)
print("kernels: fake (test), int8, 4 threads", file=sys.stderr)
print("listening on 127.0.0.1:%d" % server.server_port, file=sys.stderr, flush=True)
server.serve_forever()
'''


class TextTest(unittest.TestCase):
    def test_every_app_model_name_has_an_irodori_cpu_model(self):
        self.assertEqual(set(irodori_cpu.MODELS), set(irodori.MODELS))
        self.assertEqual(irodori_cpu.MODELS, {
            "irodori": "irodori-tts-v5", "irodori-int8": "irodori-tts-v5",
            "irodori-pdd4": "irodori-tts-v5-pdd4", "irodori-pdd2": "irodori-tts-v5-pdd2",
            "irodori-mf-int8": "irodori-tts-v5-mf"})

    def test_sentences_for_the_models_own_voice(self):
        self.assertEqual(irodori_cpu.split_sentences("おはよう。今日は晴れ！？ 「本当？」はい"),
                         ["おはよう。", "今日は晴れ！？", "「本当？」", "はい"])
        # 半角の . ! ? は、後ろが空白か文末のときだけ切る（3.14 は切らない）
        self.assertEqual(irodori_cpu.split_sentences("Pi is 3.14! Yes. Done"), ["Pi is 3.14!", "Yes.", "Done"])
        self.assertEqual(irodori_cpu.split_sentences("一行目\n二行目\n\n。"), ["一行目", "二行目"])
        self.assertEqual(irodori_cpu.split_sentences("  "), [])

    def test_requests_with_and_without_a_voice(self):
        texts = ["一つ目。二つ目。", "三つ目。"]
        self.assertEqual(irodori_cpu.plan_requests(texts, True), ["一つ目。二つ目。 三つ目。"])
        self.assertEqual(irodori_cpu.plan_requests(texts, False), ["一つ目。", "二つ目。", "三つ目。"])
        self.assertEqual(irodori_cpu.plan_requests([], True), [])
        long = ["あ" * 100 + "。"] * 60  # serve は1回に 4096 文字まで
        planned = irodori_cpu.plan_requests(long, True)
        self.assertGreater(len(planned), 1)
        self.assertTrue(all(len(p) <= irodori_cpu.REQUEST_CHARS for p in planned))
        self.assertEqual("".join(planned).replace(" ", ""), "".join(long))

    def test_wavs_are_joined_with_a_short_silence(self):
        def tone(rate=48000):
            out = io.BytesIO()
            with wave.open(out, "wb") as w:
                w.setnchannels(1)
                w.setsampwidth(2)
                w.setframerate(rate)
                w.writeframes(b"\x01\x00" * (rate // 10))
            return out.getvalue()

        with tempfile.TemporaryDirectory() as tmp:
            path = os.path.join(tmp, "out.wav")
            self.assertAlmostEqual(irodori_cpu.join_wavs([tone()], path), 0.1, places=3)
            seconds = irodori_cpu.join_wavs([tone(), tone()], path)
            self.assertAlmostEqual(seconds, 0.2 + irodori_cpu.GAP_SEC, places=3)
            with wave.open(path, "rb") as w:
                self.assertEqual((w.getnchannels(), w.getsampwidth(), w.getframerate()), (1, 2, 48000))
                self.assertAlmostEqual(w.getnframes() / 48000, seconds, places=3)
            with self.assertRaises(ValueError):
                irodori_cpu.join_wavs([tone(), tone(24000)], path)
            with self.assertRaises(ValueError):
                irodori_cpu.join_wavs([], path)

    def test_the_manager_is_chosen_by_platform(self):
        for platform, kind in (("darwin", irodori_cpu.IrodoriCpu), ("win32", irodori.Irodori),
                               ("linux", irodori.Irodori)):
            manager = irodori.create(lambda: {}, platform=platform, voice_dir="x")
            self.assertIs(type(manager), kind, platform)
        self.assertEqual((irodori.Irodori.BACKEND, irodori_cpu.IrodoriCpu.BACKEND), ("torch", "cpu"))


class FindBinaryTest(unittest.TestCase):
    def test_setting_then_path_then_local_bin(self):
        with tempfile.TemporaryDirectory() as tmp:
            chosen = os.path.join(tmp, "chosen")
            fallback = os.path.join(tmp, "irodori-cpu")
            for path in (chosen, fallback):
                open(path, "wb").close()
            with mock.patch.object(irodori_cpu.shutil, "which", lambda name: None), \
                    mock.patch.object(irodori_cpu, "BIN_FALLBACKS", [fallback]):
                self.assertEqual(irodori_cpu.find_binary(chosen), chosen)
                self.assertIsNone(irodori_cpu.find_binary(os.path.join(tmp, "nosuch")))  # 選んだものだけを見る
                self.assertEqual(irodori_cpu.find_binary(""), fallback)
            with mock.patch.object(irodori_cpu.shutil, "which", lambda name: "/somewhere/" + name), \
                    mock.patch.object(irodori_cpu, "BIN_FALLBACKS", [fallback]):
                self.assertEqual(irodori_cpu.find_binary(""), "/somewhere/irodori-cpu")
            with mock.patch.object(irodori_cpu.shutil, "which", lambda name: None), \
                    mock.patch.object(irodori_cpu, "BIN_FALLBACKS", [os.path.join(tmp, "nosuch")]):
                self.assertIsNone(irodori_cpu.find_binary(""))


class NotInstalledTest(unittest.TestCase):
    """irodori-cpu が入っていなくても、落ちずに理由を返す。"""

    def setUp(self):
        for name, value in (("which", lambda name: None),):
            patcher = mock.patch.object(irodori_cpu.shutil, name, value)
            patcher.start()
            self.addCleanup(patcher.stop)
        patcher = mock.patch.object(irodori_cpu, "BIN_FALLBACKS", [])
        patcher.start()
        self.addCleanup(patcher.stop)

    def make(self, **settings):
        started = []
        manager = irodori_cpu.IrodoriCpu(lambda: settings, popen=lambda *a, **k: started.append(a))
        self.addCleanup(manager.shutdown)
        return manager, started

    def test_problem_codes_have_a_line_in_both_languages(self):
        self.assertEqual(self.make()[0].problem(), "cpu_unset")
        self.assertEqual(self.make(irodori_cpu_bin="/no/such/irodori-cpu")[0].problem(), "cpu_missing_bin")
        for code in irodori.CPU_PROBLEM_CODES:
            self.assertIn(code, irodori_cpu.MESSAGES)
            self.assertIn(code, irodori.CONFIG_CODES)
            for lang in i18n.LANGUAGES:
                self.assertTrue(i18n.STRINGS["irodori.status." + code][lang])

    def test_generation_is_refused_with_a_clear_message_and_nothing_starts(self):
        for settings, code, words in (({}, "cpu_unset", "irodori-cpu was not found"),
                                      ({"irodori_cpu_bin": "/no/such/irodori-cpu"}, "cpu_missing_bin", "was not found")):
            manager, started = self.make(**settings)
            with self.assertRaises(irodori.IrodoriError) as caught:
                manager.synthesize("irodori-mf-int8", ["あ"], "", "x.wav")
            self.assertEqual(caught.exception.code, code)
            self.assertIn(words, str(caught.exception))
            self.assertEqual(manager.status(), ("unloaded", None))
            self.assertEqual(manager.last_error, str(caught.exception))
            self.assertEqual(started, [])

    def test_engine_marks_the_message_failed_and_keeps_running(self):
        with tempfile.TemporaryDirectory() as tmp:
            manager = irodori_cpu.IrodoriCpu(lambda: engine.settings)
            engine = eng.Engine(base=tmp, tts=lambda *a: None, player=lambda *a: "played", local_tts=manager)
            self.addCleanup(engine.irodori.shutdown)
            engine.enqueue({"text": "読めるかな。", "model": "irodori-mf-int8"})
            while engine._step():
                pass
            h = engine.history[-1]
            self.assertEqual((h["status"], h["model"]), ("failed", "irodori-mf-int8"))
            with open(os.path.join(tmp, "logs", "app.log"), encoding="utf-8") as f:
                self.assertIn("irodori-cpu was not found", f.read())
            self.assertEqual(engine.status()["irodori"], {"state": "unloaded", "pattern": None})


class ServerCase(unittest.TestCase):
    """偽物の irodori-cpu を相手に、常駐の管理を確かめる。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.binary = os.path.join(self.tmp.name, "irodori-cpu")  # 偽物。python で動かす
        with open(self.binary, "w", encoding="utf-8") as f:
            f.write(FAKE_CPU)
        self.voice = os.path.join(self.tmp.name, "me.voice.gguf")
        open(self.voice, "wb").close()
        self.settings = {"irodori_cpu_bin": self.binary, "irodori_ref_wav": self.voice, "irodori_keep_min": 10}
        self.logs, self.changes, self.procs, self.overlaps = [], [], [], []
        self.manager = irodori_cpu.IrodoriCpu(
            lambda: self.settings, log=self.logs.append,
            on_change=lambda: self.changes.append(self.manager.status()),
            log_dir=os.path.join(self.tmp.name, "logs"), voice_dir=os.path.join(self.tmp.name, "voices"),
            popen=self.popen, run=self.run_voice, measure=self.measure)
        self.addCleanup(self.manager.shutdown)
        self.out = os.path.join(self.tmp.name, "out.wav")

    def popen(self, cmd, **kwargs):
        """プロセスを起こす瞬間に、前のプロセスが残っていないことを確かめる。"""
        left = [p.pid for p in self.procs if p.poll() is None]
        if left:
            self.overlaps.append(left)
        self.envs = getattr(self, "envs", []) + [kwargs.get("env", {})]
        proc = subprocess.Popen([sys.executable, cmd[0]] + cmd[1:], **kwargs)
        self.procs.append(proc)
        return proc

    def measure(self, pid):
        """serve のプロセスの実メモリの代わり。測った PID を覚える。"""
        self.measured = getattr(self, "measured", []) + [pid]
        return getattr(self, "rss", 1932735283)

    def run_voice(self, cmd, **kwargs):
        return subprocess.run([sys.executable, cmd[0]] + cmd[1:], **kwargs)

    def lines(self, name):
        try:
            with open(os.path.join(self.tmp.name, name), encoding="utf-8") as f:
                return [json.loads(line) for line in f.read().splitlines()]
        except OSError:
            return []

    def starts(self):
        return self.lines("starts.log")

    def requests(self):
        return self.lines("requests.log")

    def running(self):
        return sum(p.poll() is None for p in self.procs)

    def flag(self, name):
        open(os.path.join(self.tmp.name, name), "w").close()

    def say(self, model="irodori-mf-int8", text="こんにちは。", caption="読み方"):
        return self.manager.synthesize(model, [text], caption, self.out)

    def fails(self, code, **kwargs):
        with self.assertRaises(irodori.IrodoriError) as caught:
            self.say(**kwargs)
        self.assertEqual(caught.exception.code, code, str(caught.exception))
        return str(caught.exception)


class ServerTest(ServerCase):
    def test_nothing_runs_until_the_first_generation(self):
        self.assertEqual(self.manager.status(), ("unloaded", None))
        self.assertIsNone(self.manager.problem())
        self.assertEqual(self.starts(), [])
        info = self.say()
        self.assertIsNotNone(info["load_sec"])
        self.assertGreaterEqual(info["gen_sec"], 0)
        self.assertEqual(self.manager.status(), ("resident", "irodori-mf-int8"))
        # serve をこの PC だけで、空いているポートで起こし、声を登録する
        self.assertEqual(self.starts(), [["serve", "irodori-tts-v5-mf", "--host", "127.0.0.1", "--port", "0",
                                          "--add-voice", "tagvoice=" + self.voice]])
        request = self.requests()[0]
        self.assertEqual(request["path"], "/v1/audio/speech")
        self.assertEqual(request["body"], {"model": "irodori-tts-v5-mf", "input": "こんにちは。", "voice": "tagvoice",
                                           "response_format": "wav", "instructions": "読み方"})
        with wave.open(self.out, "rb") as w:
            self.assertEqual((w.getframerate(), w.getnchannels()), (48000, 1))
            self.assertGreater(w.getnframes(), 0)
        self.assertEqual(self.changes[:2], [("loading", "irodori-mf-int8"), ("resident", "irodori-mf-int8")])
        self.assertEqual(self.manager.last_error, "")

    def test_requests_carry_a_key_made_for_this_launch(self):
        self.say()
        request = self.requests()[0]
        self.assertTrue(request["key"] and request["auth"])
        key = self.envs[0]["IRODORI_CPU_API_KEY"]
        self.assertGreaterEqual(len(key), 24)
        self.assertFalse(any(key in line for line in self.logs))  # ログには出さない
        self.manager.release()
        self.say()
        self.assertNotEqual(self.envs[1]["IRODORI_CPU_API_KEY"], key)

    def test_every_model_name_starts_its_irodori_cpu_model(self):
        for name, upstream in irodori_cpu.MODELS.items():
            self.say(model=name)
            self.assertEqual(self.starts()[-1][1], upstream)
            self.assertEqual(self.requests()[-1]["body"]["model"], upstream)
            self.assertEqual(self.manager.status(), ("resident", name))
        self.assertEqual(self.fails("unknown_model", model="irodori-next").count("irodori-mf-int8"), 1)

    def test_the_resident_model_is_reused(self):
        self.say()
        info = self.say(text="二回目。")
        self.assertIsNone(info["load_sec"])
        self.assertEqual(len(self.starts()), 1)
        self.assertEqual(len(self.requests()), 2)
        self.assertTrue(any("(resident)" in line for line in self.logs))

    def test_another_model_replaces_the_resident_one(self):
        self.say(model="irodori-mf-int8")
        self.say(model="irodori-pdd2")
        self.assertEqual([s[1] for s in self.starts()], ["irodori-tts-v5-mf", "irodori-tts-v5-pdd2"])
        self.assertEqual(self.overlaps, [])  # 前のプロセスが消えてから、次を起こした
        self.assertEqual(self.running(), 1)
        self.assertEqual(self.manager.worker_count(), 1)
        self.assertEqual(self.manager.status(), ("resident", "irodori-pdd2"))

    def test_keep_time(self):
        self.settings["irodori_keep_min"] = 0  # 常駐しない
        self.say()
        self.assertEqual(self.manager.status(), ("unloaded", None))
        self.assertEqual(self.running(), 0)
        self.settings["irodori_keep_min"] = 10
        self.say()
        self.manager.tick()
        self.assertEqual(self.manager.status()[0], "resident")
        self.manager._last_used -= 11 * 60  # 10分を過ぎた
        self.manager.tick()
        self.assertEqual(self.manager.status(), ("unloaded", None))
        self.assertEqual(self.running(), 0)
        self.assertTrue(any("idle for" in line for line in self.logs))
        self.settings["irodori_keep_min"] = -1  # ずっと
        self.say()
        self.manager._last_used -= 24 * 60 * 60
        self.manager.tick()
        self.assertEqual(self.manager.status()[0], "resident")

    def test_manual_release_and_shutdown(self):
        self.assertFalse(self.manager.release())
        self.say()
        self.assertTrue(self.manager.release())
        self.assertEqual((self.manager.status(), self.running()), (("unloaded", None), 0))
        self.say()
        self.manager.shutdown()
        self.assertEqual(self.running(), 0)
        self.fails("closed")  # 終了が始まったら、もう起こさない

    def test_release_while_loading(self):
        self.flag("slow-load")
        errors = []

        def run():
            try:
                self.say()
            except irodori.IrodoriError as e:
                errors.append(e.code)

        thread = threading.Thread(target=run)
        thread.start()
        deadline = time.time() + 10
        while self.manager.status()[0] != "loading" and time.time() < deadline:
            time.sleep(0.02)
        self.manager.release()
        thread.join(15)
        self.assertEqual(errors, ["released"])
        self.assertEqual((self.manager.status(), self.running()), (("unloaded", None), 0))

    def test_a_server_that_cannot_load_gives_its_reason(self):
        self.flag("fail-load")
        message = self.fails("load_failed")
        self.assertIn("cannot read the model file", message)
        self.assertIn("logs/irodori-cpu.log", message)
        self.assertEqual((self.manager.status(), self.running()), (("unloaded", None), 0))
        self.assertEqual(self.manager.last_error, message)
        with open(os.path.join(self.tmp.name, "logs", "irodori-cpu.log"), encoding="utf-8") as f:
            self.assertIn("cannot read the model file", f.read())
        os.remove(os.path.join(self.tmp.name, "fail-load"))
        self.say()  # 直したら、次は動く
        self.assertEqual(self.manager.last_error, "")

    def test_a_program_that_cannot_be_started(self):
        self.manager._popen = mock.Mock(side_effect=PermissionError("not executable"))
        self.assertIn("could not be started", self.fails("load_failed"))
        self.assertEqual(self.manager.status(), ("unloaded", None))

    def test_a_server_that_died_is_started_again(self):
        self.say()
        self.procs[0].kill()
        self.procs[0].wait(10)
        self.manager.tick()  # 落ちていたら、表示を直す
        self.assertEqual(self.manager.status(), ("unloaded", None))
        self.say()
        self.assertEqual(len(self.starts()), 2)
        self.procs[1].kill()
        self.procs[1].wait(10)
        self.say()  # tick を待たずに次が来ても、起こし直す
        self.assertEqual((len(self.starts()), self.running()), (3, 1))

    def test_a_crash_during_generation_fails_that_message_only(self):
        self.say()
        self.assertIn("irodori-cpu server stopped", self.fails("exited", text="CRASH。"))
        self.assertEqual((self.manager.status(), self.running()), (("unloaded", None), 0))
        self.say()
        self.assertEqual(self.manager.status()[0], "resident")

    def test_a_refused_request_gives_the_servers_words(self):
        message = self.fails("failed", text="ERROR。")
        self.assertIn("HTTP 400", message)
        self.assertIn("input is bad", message)
        self.say()
        self.assertEqual(self.running(), 1)


class ResidentSizeTest(ServerCase):
    """常駐中の irodori-cpu の実メモリ（アプリの側から測る）。"""

    def test_size_is_measured_after_load_and_generation_and_gone_after_release(self):
        self.assertIsNone(self.manager.resident_size())
        self.say()
        self.assertEqual(self.manager.resident_size(), {"bytes": 1932735283, "kind": "memory"})
        self.assertEqual(self.measured, [self.procs[0].pid] * 2)  # ロードの直後と、生成のあと
        self.assertEqual(irodori.gib(self.manager.resident_size()["bytes"]), "1.80")
        self.manager.release()
        self.assertIsNone(self.manager.resident_size())

    def test_size_is_refreshed_now_and_then_while_resident(self):
        self.say()
        self.rss = 2 * 2 ** 30
        self.manager.tick()  # 測ったばかりなので、まだ測り直さない
        self.assertEqual(self.manager.resident_size()["bytes"], 1932735283)
        self.manager._measured_at -= irodori_cpu.SIZE_INTERVAL + 1
        before = len(self.changes)
        self.manager.tick()
        self.assertEqual(self.manager.resident_size(), {"bytes": 2 * 2 ** 30, "kind": "memory"})
        self.assertGreater(len(self.changes), before)  # 画面に知らせる
        self.manager.release()
        self.manager._measured_at -= irodori_cpu.SIZE_INTERVAL + 1
        count = len(self.measured)
        self.manager.tick()  # 降ろしたあとは測らない
        self.assertEqual(len(self.measured), count)

    def test_a_size_that_cannot_be_measured_is_left_out(self):
        self.rss = None
        self.say()
        self.assertEqual(self.manager.status()[0], "resident")
        self.assertIsNone(self.manager.resident_size())
        self.manager._measure = mock.Mock(side_effect=RuntimeError("ps broke"))
        self.say(text="測れなくても読むよ。")  # 測れないだけで、生成は止めない
        self.assertIsNone(self.manager.resident_size())

    def test_rss_is_read_from_ps(self):
        calls = []

        def ps(cmd, **kwargs):
            calls.append(cmd)
            return mock.Mock(returncode=0, stdout=" 1887436\n")

        self.assertEqual(irodori_cpu.process_rss(4321, run=ps), 1887436 * 1024)
        self.assertEqual(calls, [["ps", "-o", "rss=", "-p", "4321"]])
        for result in (mock.Mock(returncode=1, stdout=""), mock.Mock(returncode=0, stdout="RSS\n"),
                       mock.Mock(returncode=0, stdout="0\n")):
            self.assertIsNone(irodori_cpu.process_rss(1, run=lambda *a, **k: result))
        self.assertIsNone(irodori_cpu.process_rss(1, run=mock.Mock(side_effect=FileNotFoundError("ps"))))


class VoiceTest(ServerCase):
    def test_no_voice_file_reads_one_sentence_per_request(self):
        self.settings["irodori_ref_wav"] = ""
        self.assertEqual(self.manager.voice_name(), "")
        self.manager.synthesize("irodori-mf-int8", ["一つ目。二つ目。", "三つ目。"], "読み方", self.out)
        self.assertNotIn("--add-voice", self.starts()[0])
        bodies = [r["body"] for r in self.requests()]
        self.assertEqual([b["input"] for b in bodies], ["一つ目。", "二つ目。", "三つ目。"])
        self.assertEqual({b["voice"] for b in bodies}, {"none"})
        with wave.open(self.out, "rb") as w:  # 3つをつなげて、間に無音を挟む
            self.assertAlmostEqual(w.getnframes() / 48000, 0.3 + 2 * irodori_cpu.GAP_SEC, places=2)

    def test_with_a_voice_file_the_whole_text_goes_in_one_request(self):
        self.manager.synthesize("irodori-mf-int8", ["一つ目。二つ目。", "三つ目。"], "読み方", self.out)
        self.assertEqual([r["body"]["input"] for r in self.requests()], ["一つ目。二つ目。 三つ目。"])
        self.assertEqual(self.manager.voice_name(), "me.voice.gguf")

    def test_a_refusal_about_the_voice_asks_for_a_voice_file(self):
        self.settings["irodori_ref_wav"] = ""
        with mock.patch.object(irodori_cpu, "split_sentences", lambda text: [text]):
            with self.assertRaises(irodori.IrodoriError) as caught:
                self.manager.synthesize("irodori-mf-int8", ["一つ目。二つ目。"], "", self.out)
        self.assertEqual(caught.exception.code, "need_voice")
        self.assertIn("voice file", str(caught.exception))
        self.assertEqual(self.manager.status()[0], "resident")  # サーバーは無事なので、降ろさない

    def test_changing_the_voice_file_starts_the_server_again(self):
        self.say()
        other = os.path.join(self.tmp.name, "other.voice.gguf")
        open(other, "wb").close()
        self.settings["irodori_ref_wav"] = other
        self.say()
        self.assertEqual([s[-1] for s in self.starts()], ["tagvoice=" + self.voice, "tagvoice=" + other])
        self.assertEqual((self.overlaps, self.running()), ([], 1))

    def test_a_missing_voice_file_is_refused_and_the_resident_model_stays(self):
        self.say()
        self.settings["irodori_ref_wav"] = os.path.join(self.tmp.name, "gone.voice.gguf")
        self.fails("missing_ref")
        self.assertEqual((self.manager.status()[0], self.running()), ("resident", 1))

    def test_a_wave_file_is_made_into_a_voice_file_once(self):
        ref = os.path.join(self.tmp.name, "ref.wav")
        open(ref, "wb").close()
        self.settings["irodori_ref_wav"] = ref
        self.say()
        made = self.lines("voice.log")
        self.assertEqual(len(made), 1)
        self.assertEqual(made[0][:4], ["voice", "--model", "irodori-tts-v5-mf", ref])
        voice_file = made[0][4]
        self.assertTrue(voice_file.endswith(".voice.gguf"))
        self.assertEqual(os.path.dirname(voice_file), os.path.join(self.tmp.name, "voices"))
        self.assertEqual(self.starts()[0][-1], "tagvoice=" + voice_file)
        self.assertEqual(self.requests()[0]["body"]["voice"], "tagvoice")
        self.manager.release()
        self.say()
        self.assertEqual(len(self.lines("voice.log")), 1)  # 2度目は作り直さない
        self.assertEqual(self.manager.voice_name(), "ref.wav")

    def test_a_recording_that_cannot_be_used_says_why(self):
        ref = os.path.join(self.tmp.name, "BAD.mp3")
        open(ref, "wb").close()
        self.settings["irodori_ref_wav"] = ref
        message = self.fails("voice_failed")
        self.assertIn("not a WAVE file", message)
        self.assertEqual((self.starts(), self.manager.status()), ([], ("unloaded", None)))


class EngineTest(ServerCase):
    """アプリの本体から、履歴に残るまで。"""

    def setUp(self):
        super().setUp()
        self.played = []

        def to_opus(src, dest):
            with wave.open(src, "rb") as w:
                self.assertGreater(w.getnframes(), 0)
            with open(dest, "wb") as out:
                out.write(b"opus")

        patcher = mock.patch.object(eng, "to_opus", to_opus)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.base = os.path.join(self.tmp.name, "app")
        self.engine = eng.Engine(base=self.base, tts=lambda *a: self.fail("Fish Audio was called"),
                                 player=lambda path, *a: self.played.append(path) or "played",
                                 local_tts=self.manager)
        self.manager._settings = lambda: self.engine.settings
        self.engine.update_settings(irodori_cpu_bin=self.binary, irodori_ref_wav=self.voice)

    def test_a_message_is_made_played_and_listed_with_its_time(self):
        self.engine.enqueue({"text": "[明るく]できたよ！", "model": "irodori-mf-int8", "voice": "fish-voice-1"})
        while self.engine._step():
            pass
        h = self.engine.history[-1]
        self.assertEqual((h["status"], h["model"], h["reference_id"]), ("played", "irodori-mf-int8", "me.voice.gguf"))
        self.assertIsInstance(h["gen_sec"], float)
        self.assertEqual(h["gen_sec"], round(h["gen_sec"], 2))  # 所要時間は小数2桁
        self.assertEqual(len(self.played), 1)
        body = self.requests()[0]["body"]
        self.assertEqual(body["input"], "できたよ！")  # 演技タグは本文から外して
        self.assertEqual(body["instructions"], "明るく、" + irodori.EMOTION_SUFFIX)  # 読み方の指示に回す
        self.assertEqual(self.engine.status()["irodori"], {
            "state": "resident", "pattern": "irodori-mf-int8", "resident_gib": 1.8, "resident_kind": "memory"})
        self.assertEqual(appmod.App.voice_label(h, {}), "me")

    def test_settings_default_and_example(self):
        fresh = eng.Engine(base=os.path.join(self.tmp.name, "fresh"), local_tts=self.manager).settings
        self.assertEqual(fresh["irodori_cpu_bin"], "")
        with open(os.path.join(ROOT, "settings.example.json"), encoding="utf-8") as f:
            example = json.load(f)
        self.assertEqual(set(example), set(eng.DEFAULT_SETTINGS))
        self.assertEqual(example["irodori_cpu_bin"], "")  # 見本には、個人の場所を書かない
        again = eng.Engine(base=self.base, local_tts=self.manager).settings
        self.assertEqual(again["irodori_cpu_bin"], self.binary)


class WindowTest(ServerCase):
    def setUp(self):
        super().setUp()
        self.engine = eng.Engine(base=os.path.join(self.tmp.name, "app"), tts=lambda *a: None,
                                 player=lambda *a: "played", local_tts=self.manager)
        self.manager._settings = lambda: self.engine.settings
        try:
            self.root = tk.Tk()
        except tk.TclError as e:
            self.skipTest(f"no display: {e}")
        self.root.withdraw()
        self.app = appmod.App(self.root, self.engine)
        self.addCleanup(self.close)

    def close(self):
        self.root.after_cancel(self.app._poll_job)
        self.root.destroy()

    def test_the_section_is_the_irodori_cpu_one(self):
        self.assertTrue(self.app.irodori_cpu)
        with mock.patch.object(irodori_cpu, "find_binary", lambda setting="": setting or None):
            for lang in i18n.LANGUAGES:
                self.engine.update_settings(language=lang, irodori_cpu_bin="", irodori_ref_wav="")
                self.app.show_irodori()
                self.assertEqual(self.app.irodori_status.get(), i18n.t("irodori.status.cpu_unset"))
                self.assertEqual(self.app.irodori_dir.get(), i18n.t("irodori.no_dir"))
                self.assertEqual(self.app.irodori_ref.get(), i18n.t("irodori.no_ref"))
        with mock.patch.object(irodori_cpu, "find_binary", lambda setting="": setting or "/opt/bin/irodori-cpu"):
            self.app.show_irodori()  # 選んでいなくても、見つかったものを出す
            self.assertEqual(self.app.irodori_dir.get(), i18n.t("irodori.auto_bin", path="/opt/bin/irodori-cpu"))
            self.assertEqual(self.app.irodori_status.get(), i18n.t("irodori.status.unloaded"))
        self.engine.update_settings(irodori_cpu_bin=self.binary, irodori_ref_wav=self.voice)
        self.app.show_irodori()
        self.assertEqual((self.app.irodori_dir.get(), self.app.irodori_ref.get()), (self.binary, self.voice))

    def test_model_notes_and_tips_exist_in_both_languages(self):
        labels = appmod.model_labels(self.engine)
        self.assertEqual(len(labels), len(appmod.MODEL_PRESETS))
        for lang in i18n.LANGUAGES:
            for name, note in appmod.MODEL_PRESETS:
                if irodori.is_irodori(name):
                    self.assertTrue(i18n.STRINGS[note + ".cpu"][lang])
            for key in ("irodori.dir", "irodori.ref", "tip.irodori.status", "tip.irodori.keep",
                        "tip.irodori.release", "tip.irodori.dir", "tip.irodori.ref"):
                self.assertTrue(i18n.STRINGS[key + ".cpu"][lang], key)
        i18n.set_language("en")
        labels = appmod.model_labels(self.engine)
        self.assertIn("irodori-mf-int8 (local, MeanFlow, fast, recommended)", labels)
        self.assertIn("irodori-int8 (local, same as irodori)", labels)
        self.assertIn("drama-3 (default, follows acting directions)", labels)

    def test_state_line_follows_the_server(self):
        self.engine.update_settings(irodori_cpu_bin=self.binary, irodori_ref_wav=self.voice)
        self.say()
        self.app.show_irodori()
        self.assertEqual(self.app.irodori_status.get(), i18n.t("irodori.status.resident", model="irodori-mf-int8")
                         + i18n.t("irodori.size.memory", gib="1.80"))
        self.manager.release()
        self.app.show_irodori()
        self.assertEqual(self.app.irodori_status.get(), i18n.t("irodori.status.unloaded"))


if __name__ == "__main__":
    unittest.main()
