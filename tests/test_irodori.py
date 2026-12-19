"""Irodori-TTS（この PC の中の音声合成）のつなぎ込みのテスト。

本物の Irodori-TTS も GPU も使わない。推論プロセスは、同じ約束で返事だけする偽物のスクリプトに
差し替える。音は出ない。
"""
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import tkinter as tk
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import yomiage_tagvoice as appmod  # noqa: E402
import engine as eng  # noqa: E402
import i18n  # noqa: E402
import irodori  # noqa: E402

# 本物の irodori_worker.py と同じ約束で動く偽物。合成の代わりに、受け取った依頼を wav の場所に書く。
FAKE_WORKER = r'''
import json, os, sys, time
args = sys.argv[1:]
checkpoint = args[args.index("--checkpoint") + 1]
here = os.path.dirname(os.path.abspath(__file__))
with open(os.path.join(here, "pids.log"), "a") as f:
    f.write(str(os.getpid()) + "\n")
print(json.dumps({"event": "started", "pid": os.getpid()}), flush=True)
if os.path.exists(os.path.join(here, "slow-load")):
    time.sleep(1.5)
with open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "starts.log"), "a") as f:
    f.write(checkpoint + " " + args[args.index("--pdd-steps") + 1] + " " + args[args.index("--precision") + 1] + "\n")
if "FAIL-LOAD" in args[args.index("--repo") + 1]:
    print(json.dumps({"event": "error", "error": "RuntimeError: no GPU"}), flush=True)
    sys.exit(1)
print("noise from a library", flush=True)
# 本物は、PyTorch が GPU に確保しているメモリを知らせる。no-vram があれば、知らせない古いワーカーのふり
sizes = not os.path.exists(os.path.join(here, "no-vram"))
print(json.dumps(dict({"event": "ready", "load_sec": 0.01}, **({"vram_bytes": 3 * 2 ** 30} if sizes else {}))), flush=True)
for line in sys.stdin:
    req = json.loads(line)
    if "CRASH" in req["texts"][0]:
        os._exit(3)
    if "ERROR" in req["texts"][0]:
        print(json.dumps({"id": req["id"], "ok": False, "error": "ValueError: bad text"}), flush=True)
        continue
    with open(req["out"], "w", encoding="utf-8") as f:
        json.dump(req, f)
    print(json.dumps(dict({"id": req["id"], "ok": True, "gen_sec": 0.01, "audio_sec": 1.0},
                          **({"vram_bytes": 3435973836} if sizes else {}))), flush=True)
'''


class PrepareTest(unittest.TestCase):
    def test_no_tag_gives_the_plain_caption(self):
        self.assertEqual(irodori.prepare("おはよう。今日は晴れだよ。"),
                         (["おはよう。今日は晴れだよ。"], irodori.PLAIN_CAPTION))

    def test_acting_tags_move_from_the_text_to_the_caption(self):
        chunks, caption = irodori.prepare("[明るく]やった！[嬉しそうに]うまくいったよ。")
        self.assertEqual(chunks, ["やった！ うまくいったよ。"])
        self.assertEqual(caption, "明るく、嬉しそうに、" + irodori.EMOTION_SUFFIX)

    def test_no_fish_markup_is_left_to_be_read_aloud(self):
        text = ("[ため息をついて]<soft>ごめんね</soft>、<whisper>ないしょだよ</whisper>。"
                "<|phoneme_start|>a<|phoneme_end|> <slow>ゆっくり</slow> [sighing]")
        chunks, caption = irodori.prepare(text)
        spoken = "".join(chunks)
        for mark in "[]<>|":
            self.assertNotIn(mark, spoken)
        for word in ("soft", "whisper", "slow", "phoneme", "ため息", "sighing"):
            self.assertNotIn(word, spoken)
        self.assertIn("ごめんね", spoken)
        self.assertIn("ないしょだよ", spoken)
        self.assertEqual(caption, "ため息をついて、やわらかく、ささやくように、ゆっくり、" + irodori.EMOTION_SUFFIX)

    def test_english_acting_tags_become_the_japanese_ones(self):
        self.assertEqual(irodori.prepare("[Cheerfully] Hello. [whispering]")[1],
                         "明るく、ささやいて、" + irodori.EMOTION_SUFFIX)
        # 一覧に無いタグは、書かれたまま読み方の指示に入る
        self.assertEqual(irodori.prepare("[眠そうに]おやすみ")[1], "眠そうに、" + irodori.EMOTION_SUFFIX)

    def test_same_tag_twice_counts_once_and_the_caption_is_capped(self):
        self.assertEqual(irodori.prepare("[明るく]あ。[明るく]い。")[1], "明るく、" + irodori.EMOTION_SUFFIX)
        many = "".join(f"[タグ{i}]" for i in range(10)) + "本文"
        self.assertEqual(irodori.prepare(many)[1].count("タグ"), irodori.CAPTION_TAGS_MAX)

    def test_cleaning_and_markdown_links(self):
        chunks, caption = irodori.prepare(
            "**結果** は [こちらの表](https://example.com/a) を見てね https://example.com/b", eng.clean_for_speech)
        self.assertEqual(chunks, ["結果 は こちらの表 を見てね"])
        self.assertEqual(caption, irodori.PLAIN_CAPTION)

    def test_nothing_to_read(self):
        self.assertEqual(irodori.prepare("[明るく] <soft></soft> 。")[0], [])
        self.assertEqual(irodori.prepare("  ")[0], [])

    def test_long_text_is_split_at_sentence_ends(self):
        text = "これは長い文章のテストです。" * 20 + "最後まで読めたかな？"
        chunks = irodori.split_text(text)
        self.assertGreater(len(chunks), 1)
        self.assertTrue(all(len(c) <= irodori.CHUNK_CHARS for c in chunks))
        self.assertEqual("".join(chunks), text)
        self.assertTrue(all(c.endswith(("。", "？")) for c in chunks))

    def test_one_long_sentence_is_cut_at_a_comma_or_by_length(self):
        chunks = irodori.split_text("あいうえお、" * 50)
        self.assertTrue(all(len(c) <= irodori.CHUNK_CHARS and c.endswith("、") for c in chunks))
        chunks = irodori.split_text("あ" * 300)
        self.assertEqual([len(c) for c in chunks], [120, 120, 60])

    def test_keep_minutes(self):
        for value, expected in ((0, 0), (5, 5), (10.0, 10), (0.5, 0.5), (-1, -1), (-7, -1),
                                (99999, irodori.KEEP_MAX), (True, None), ("10", None), (None, None)):
            self.assertEqual(irodori.clean_keep_minutes(value), expected, value)
        self.assertEqual(irodori.KEEP_CHOICES, [0, 5, 10, 30, 60, -1])

    def test_model_names(self):
        self.assertEqual(set(irodori.MODELS), {"irodori", "irodori-pdd4", "irodori-pdd2", "irodori-int8", "irodori-mf-int8"})
        for name in ("irodori", "Irodori-PDD4", " irodori-pdd2 ", "irodori-next"):
            self.assertTrue(irodori.is_irodori(name), name)
        for name in ("drama-3", "s3-pro-free", "", None):
            self.assertFalse(irodori.is_irodori(name), name)
        self.assertEqual(irodori.model_key(" Irodori-PDD4 "), "irodori-pdd4")
        self.assertIsNone(irodori.model_key("irodori-next"))


class ManagerCase(unittest.TestCase):
    """偽物の推論プロセスを相手に、常駐の管理を確かめる。"""

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.dir = os.path.join(self.tmp.name, "Irodori-TTS")
        os.makedirs(self.dir)
        self.worker = os.path.join(self.tmp.name, "fake_worker.py")
        with open(self.worker, "w", encoding="utf-8") as f:
            f.write(FAKE_WORKER)
        self.ref = os.path.join(self.tmp.name, "ref.wav")
        open(self.ref, "wb").close()
        self.settings = {"irodori_dir": self.dir, "irodori_ref_wav": self.ref, "irodori_keep_min": 10}
        self.logs, self.changes = [], []
        patcher = mock.patch.object(irodori, "find_python", lambda folder: sys.executable)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.procs, self.overlaps = [], []
        self.manager = irodori.Irodori(lambda: self.settings, log=self.logs.append,
                                       on_change=lambda: self.changes.append(self.manager.status()),
                                       log_dir=os.path.join(self.tmp.name, "logs"), worker=self.worker,
                                       popen=self.popen)
        self.addCleanup(self.manager.shutdown)
        self.out = os.path.join(self.tmp.name, "out.wav")

    def pids(self):
        """これまでに起動した偽ワーカーの、本体の PID。"""
        try:
            with open(os.path.join(self.tmp.name, "pids.log")) as f:
                return [int(line) for line in f.read().split()]
        except OSError:
            return []

    @staticmethod
    def alive(pid):
        return not irodori._RealProcess(pid)._gone()

    def popen(self, *args, **kwargs):
        """プロセスを起こす瞬間に、前のプロセス（入り口も本体も）が残っていないことを確かめる。"""
        left = [p.pid for p in self.procs if p.poll() is None] + [p for p in self.pids() if self.alive(p)]
        if left:
            self.overlaps.append(left)
        proc = subprocess.Popen(*args, **kwargs)
        self.procs.append(proc)
        return proc

    def running(self):
        """いま生きている偽ワーカーの本体の数。"""
        return sum(self.alive(pid) for pid in self.pids())

    def starts(self):
        try:
            with open(os.path.join(self.tmp.name, "starts.log")) as f:
                return f.read().split("\n")[:-1]
        except OSError:
            return []

    def say(self, model="irodori-pdd4", text="こんにちは"):
        return self.manager.synthesize(model, [text], "読み方", self.out)


class ResidentSizeTest(ManagerCase):
    """常駐中のモデルの大きさ（推論プロセスが知らせてくる VRAM）。"""

    def test_size_is_known_only_while_resident(self):
        self.assertIsNone(self.manager.resident_size())
        seen = []
        self.manager._on_change = lambda: seen.append((self.manager.status()[0], self.manager.resident_size()))
        self.say()
        # ロードの直後の値が出て、生成のあとに新しい値に変わる
        self.assertIn(("resident", {"bytes": 3 * 2 ** 30, "kind": "vram"}), seen)
        self.assertEqual(self.manager.resident_size(), {"bytes": 3435973836, "kind": "vram"})
        self.assertEqual(irodori.gib(3435973836), "3.20")
        self.manager.release()
        self.assertIsNone(self.manager.resident_size())

    def test_a_worker_that_does_not_report_gives_no_number(self):
        open(os.path.join(self.tmp.name, "no-vram"), "w").close()
        self.say()
        self.assertEqual(self.manager.status()[0], "resident")
        self.assertIsNone(self.manager.resident_size())  # 分からないときは、数字を作らない

    def test_only_real_sizes_are_accepted(self):
        for value, expected in ((3435973836, 3435973836), (1.5e9, 1500000000), (0, None), (-5, None),
                                (None, None), ("3.2", None), (True, None)):
            self.assertEqual(irodori.clean_bytes(value), expected, value)
        self.assertEqual((irodori.gib(2 ** 30), irodori.gib(1932735283)), ("1.00", "1.80"))

    def test_the_worker_reads_its_own_vram_from_torch(self):
        import irodori_worker

        class Cuda:
            reserved = 3435973836

            @classmethod
            def memory_reserved(cls):
                if cls.reserved is None:
                    raise RuntimeError("no CUDA")
                return cls.reserved

        fake = mock.Mock()
        fake.cuda = Cuda
        with mock.patch.dict(sys.modules, {"torch": fake}):
            self.assertEqual(irodori_worker.vram_bytes(), 3435973836)
            Cuda.reserved = 0
            self.assertIsNone(irodori_worker.vram_bytes())
            Cuda.reserved = None
            self.assertIsNone(irodori_worker.vram_bytes())
        with mock.patch.dict(sys.modules, {"torch": None}):  # torch が無い
            self.assertIsNone(irodori_worker.vram_bytes())


class ManagerTest(ManagerCase):
    def test_nothing_runs_until_the_first_generation(self):
        self.assertEqual(self.manager.status(), ("unloaded", None))
        self.assertIsNone(self.manager.problem())
        self.assertEqual(self.starts(), [])
        info = self.say()
        self.assertIsNotNone(info["load_sec"])
        self.assertEqual(self.manager.status(), ("resident", "irodori-pdd4"))
        self.assertEqual(self.starts(), ["dena-ai/Irodori-TTS-v5-Small-PDD-4step 4 bf16"])
        with open(self.out, encoding="utf-8") as f:
            request = json.load(f)
        self.assertEqual((request["texts"], request["caption"], request["ref_wav"]),
                         (["こんにちは"], "読み方", self.ref))
        self.assertIn(("loading", "irodori-pdd4"), self.changes)

    def test_times_in_the_log_have_two_decimals(self):
        self.say()
        self.say()
        self.manager._last_used -= 11 * 60
        self.manager.tick()
        text = "\n".join(self.logs)
        self.assertRegex(text, r"irodori-pdd4 loaded in \d+\.\d{2}s\n")
        self.assertRegex(text, r"generated with irodori-pdd4 in \d+\.\d{2}s after loading for \d+\.\d{2}s\n")
        self.assertRegex(text, r"generated with irodori-pdd4 in \d+\.\d{2}s \(resident\)")
        self.assertRegex(text, r"idle for \d+\.\d{2} min\)")
        self.assertNotRegex(text, r"\d\.\d(\d{2,})?(s| min)\b")  # 1桁や3桁以上は無い

    def test_stays_resident_and_is_reused(self):
        self.say()
        proc = self.manager._worker.proc
        info = self.say()
        self.assertIsNone(info["load_sec"])  # ロードし直していない
        self.assertIs(self.manager._worker.proc, proc)
        self.assertEqual(len(self.starts()), 1)

    def test_only_one_pattern_is_kept(self):
        self.say("irodori-pdd4")
        first = self.manager._worker.proc
        self.say("irodori")
        self.assertIsNotNone(first.poll())  # 前のパターンのプロセスは終わっている
        self.assertEqual(self.manager.status(), ("resident", "irodori"))
        self.say("irodori-pdd2")
        self.say("irodori-int8")
        self.say("irodori-mf-int8")
        self.assertEqual(self.manager.status(), ("resident", "irodori-mf-int8"))
        self.assertEqual(self.starts(), [
            "dena-ai/Irodori-TTS-v5-Small-PDD-4step 4 bf16",
            "Aratako/Irodori-TTS-v5-Small 0 bf16",
            "dena-ai/Irodori-TTS-v5-Small-PDD-2step 2 bf16",
            "Aratako/Irodori-TTS-v5-Small-Quantized/int8-weight-only 0 bf16",
            "awepo/Irodori-TTS-v5-Small-MF-Quantized/int8-weight-only 0 bf16"])

    def test_manual_release(self):
        self.say()
        proc = self.manager._worker.proc
        self.assertTrue(self.manager.release())
        self.assertIsNotNone(proc.poll())
        self.assertEqual(self.manager.status(), ("unloaded", None))
        self.assertFalse(self.manager.release())  # 載っていなければ何もしない
        self.assertIsNotNone(self.say()["load_sec"])  # 次の生成で、またロードする

    def test_idle_release_after_the_keep_time(self):
        self.say()
        self.manager.tick()
        self.assertEqual(self.manager.status()[0], "resident")
        self.manager._last_used -= 9 * 60
        self.manager.tick()
        self.assertEqual(self.manager.status()[0], "resident")
        self.manager._last_used -= 2 * 60
        self.manager.tick()
        self.assertEqual(self.manager.status(), ("unloaded", None))
        self.assertTrue(any("idle for" in line for line in self.logs))

    def test_keep_forever_and_keep_never(self):
        self.settings["irodori_keep_min"] = irodori.KEEP_FOREVER
        self.say()
        self.manager._last_used -= 30 * 24 * 3600
        self.manager.tick()
        self.assertEqual(self.manager.status()[0], "resident")
        self.settings["irodori_keep_min"] = irodori.KEEP_NEVER
        proc = self.manager._worker.proc
        self.say()  # 終わったら、すぐ解放する
        self.assertIsNotNone(proc.poll())
        self.assertEqual(self.manager.status(), ("unloaded", None))
        self.assertIsNotNone(self.say()["load_sec"])  # 毎回ロードする
        self.assertEqual(self.manager.status(), ("unloaded", None))

    def test_a_crashed_worker_is_started_again_next_time(self):
        self.say()
        with self.assertRaises(irodori.IrodoriError):
            self.say(text="CRASH")
        self.assertEqual(self.manager.status(), ("unloaded", None))
        self.assertTrue(self.manager.last_error)
        self.assertIsNotNone(self.say()["load_sec"])
        self.assertEqual(self.manager.last_error, "")
        # 待っている間に落ちたものは、tick() が見つけて表示を直す
        self.manager._worker.proc.kill()
        self.manager._worker.proc.wait(5)
        self.manager.tick()
        self.assertEqual(self.manager.status(), ("unloaded", None))
        self.assertIsNotNone(self.say()["load_sec"])

    def test_a_failed_generation_is_reported(self):
        with self.assertRaises(irodori.IrodoriError) as caught:
            self.say(text="ERROR")
        self.assertIn("bad text", str(caught.exception))

    def test_load_failure(self):
        self.settings["irodori_dir"] = os.path.join(self.tmp.name, "FAIL-LOAD")
        os.makedirs(self.settings["irodori_dir"])
        with self.assertRaises(irodori.IrodoriError) as caught:
            self.say()
        self.assertEqual(caught.exception.code, "load_failed")
        self.assertIn("no GPU", str(caught.exception))
        self.assertEqual(self.manager.status(), ("unloaded", None))

    def test_shutdown_ends_the_worker(self):
        self.say()
        proc = self.manager._worker.proc
        self.manager.shutdown()
        self.assertIsNotNone(proc.poll())

    def test_unknown_pattern_and_missing_reference_leave_the_resident_model_alone(self):
        self.say()
        with self.assertRaises(irodori.IrodoriError) as caught:
            self.say("irodori-next")
        self.assertEqual(caught.exception.code, "unknown_model")
        self.settings["irodori_ref_wav"] = os.path.join(self.tmp.name, "nosuch.wav")
        with self.assertRaises(irodori.IrodoriError) as caught:
            self.say()
        self.assertEqual(caught.exception.code, "missing_ref")
        self.assertEqual(self.manager.status(), ("resident", "irodori-pdd4"))

    def test_no_reference_means_the_models_own_voice(self):
        self.settings["irodori_ref_wav"] = ""
        self.assertEqual(self.manager.voice_name(), "")
        self.say()
        with open(self.out, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["ref_wav"], "")


class OneModelAtATimeTest(ManagerCase):
    """VRAM に載るモデル（= 推論プロセス）は、どの瞬間も多くて1つ。"""

    def tearDown(self):
        self.manager.shutdown()
        self.assertEqual(self.overlaps, [])  # 前のプロセスが残ったまま、次を起こしたことは無い
        self.assertEqual(self.running(), 0)
        self.assertEqual(self.manager.worker_count(), 0)

    def test_switching_patterns_ends_the_previous_process_first(self):
        for model in list(irodori.MODELS) * 2:
            self.say(model)
            self.assertEqual((self.running(), self.manager.worker_count()), (1, 1))
            self.assertEqual(self.manager.status(), ("resident", model))
        self.assertEqual(len(self.pids()), 2 * len(irodori.MODELS))

    def test_release_while_loading_then_another_pattern(self):
        open(os.path.join(self.tmp.name, "slow-load"), "w").close()
        errors = []

        def first():
            try:
                self.say("irodori")
            except irodori.IrodoriError as e:
                errors.append(e)

        thread = threading.Thread(target=first)
        thread.start()
        deadline = time.time() + 10
        while self.manager.status()[0] != "loading" and time.time() < deadline:
            time.sleep(0.01)
        self.assertTrue(self.manager.release())  # ロードの途中で解放
        self.assertEqual(self.running(), 0)  # 戻ってきた時点で、本体はもういない
        thread.join(10)
        self.assertEqual(len(errors), 1)
        self.say("irodori-pdd2")  # すぐ別のパターンを頼んでも、重ならない
        self.assertEqual((self.running(), self.manager.status()), (1, ("resident", "irodori-pdd2")))

    def test_a_request_during_a_load_waits_and_then_swaps(self):
        open(os.path.join(self.tmp.name, "slow-load"), "w").close()
        threads = [threading.Thread(target=self.say, args=(model,)) for model in ("irodori", "irodori-pdd4")]
        for thread in threads:
            thread.start()
            time.sleep(0.3)  # 1つ目のロード中に、2つ目が来る
        peak = 0
        while any(thread.is_alive() for thread in threads):
            peak = max(peak, self.running())
            time.sleep(0.01)
        self.assertEqual(peak, 1)
        self.assertEqual(self.manager.worker_count(), 1)

    def test_rapid_requests_releases_and_ticks_from_many_threads(self):
        self.settings["irodori_keep_min"] = 0.0005  # 0.03秒でアイドル解放になる
        stop = threading.Event()
        peak = [0]

        def watch():
            while not stop.is_set():
                peak[0] = max(peak[0], self.running(), self.manager.worker_count())
                time.sleep(0.005)

        def speak(models):
            for model in models:
                try:
                    self.say(model)
                except irodori.IrodoriError:
                    pass  # 解放と重なって失敗するのは構わない

        def disturb():
            while not stop.is_set():
                self.manager.tick()
                if stop.wait(0.3):  # ときどき、ロードや生成の途中にも解放が割り込む
                    break
                self.manager.release()

        names = list(irodori.MODELS)
        watcher = threading.Thread(target=watch)
        disturber = threading.Thread(target=disturb)
        speakers = [threading.Thread(target=speak, args=(names[i:] + names[:i],)) for i in range(3)]
        for thread in [watcher, disturber] + speakers:
            thread.start()
        for thread in speakers:
            thread.join(120)
        stop.set()
        watcher.join(5)
        disturber.join(15)
        self.assertEqual(peak[0], 1)
        self.assertGreaterEqual(len(self.pids()), len(names))  # 何度も載せ替えが起きている

    def test_no_new_model_while_the_old_process_cannot_be_confirmed_dead(self):
        self.say("irodori")
        stuck = self.manager._worker
        with mock.patch.object(irodori._Worker, "end", lambda self, timeout=None: False):
            with self.assertRaises(irodori.IrodoriError) as caught:
                self.say("irodori-pdd4")
        self.assertEqual(caught.exception.code, "busy")
        self.assertEqual(len(self.procs), 1)  # 次のプロセスは起こしていない
        self.assertEqual(self.manager.status(), ("unloaded", None))
        self.assertEqual(self.manager.worker_count(), 1)
        self.assertTrue(any("did not exit" in line for line in self.logs))
        self.say("irodori-pdd4")  # 消えたのを確かめられたら、次を載せる
        self.assertFalse(self.alive(stuck.real.pid if stuck.real else stuck.proc.pid))
        self.assertEqual(self.manager.worker_count(), 1)

    def test_nothing_is_started_after_shutdown(self):
        self.say()
        self.manager.shutdown()
        with self.assertRaises(irodori.IrodoriError) as caught:
            self.say()
        self.assertEqual(caught.exception.code, "closed")
        self.assertEqual(len(self.procs), 1)

    def test_every_route_of_the_app_shares_the_one_process(self):
        """メッセージの model・設定のモデル・画面で書いた文章・履歴からの別モデル再生。"""
        played = []
        with mock.patch.object(eng, "to_opus", lambda src, dest: open(dest, "wb").close()):
            engine = eng.Engine(base=os.path.join(self.tmp.name, "app"), tts=lambda *a: open(a[1], "wb").close(),
                                player=lambda path, vol, stop: played.append(path) or "played",
                                local_tts=self.manager)
            self.settings.update(engine.settings, irodori_dir=self.dir, irodori_ref_wav=self.ref)

            def drain():
                while engine._step():
                    self.assertLessEqual(self.running(), 1)

            engine.enqueue({"text": "メッセージで指定", "model": "irodori-pdd4"})
            drain()
            engine.update_settings(tts_model="irodori-int8")
            engine.enqueue({"text": "設定のモデル"})
            drain()
            engine.compose("画面で書いた文章", model="irodori-pdd2")
            drain()
            engine.replay_with_model(engine.history[0]["id"], "irodori-mf-int8")
            drain()
            engine.replay_with_model(engine.history[0]["id"], "irodori")
            engine.enqueue({"text": "続けて別のモデル", "model": "irodori-pdd4"})
            drain()
        self.assertEqual([h["status"] for h in engine.history], ["played"] * 6)
        self.assertEqual([h["model"] for h in engine.history],
                         ["irodori-pdd4", "irodori-int8", "irodori-pdd2", "irodori-mf-int8", "irodori", "irodori-pdd4"])
        self.assertEqual((len(self.pids()), self.running()), (6, 1))


class NotInstalledTest(unittest.TestCase):
    """Irodori-TTS が入っていない環境。"""

    def make(self, **settings):
        return irodori.Irodori(lambda: settings)

    def test_problem_codes(self):
        with tempfile.TemporaryDirectory() as tmp:
            self.assertEqual(self.make().problem(), "unset")
            self.assertEqual(self.make(irodori_dir="").problem(), "unset")
            self.assertEqual(self.make(irodori_dir=os.path.join(tmp, "nosuch")).problem(), "missing_dir")
            self.assertEqual(self.make(irodori_dir=tmp).problem(), "missing_python")
            for code in irodori.PROBLEM_CODES:
                for lang in i18n.LANGUAGES:
                    self.assertTrue(i18n.STRINGS["irodori.status." + code][lang])

    def test_generation_is_refused_with_a_clear_message(self):
        manager = self.make()
        with self.assertRaises(irodori.IrodoriError) as caught:
            manager.synthesize("irodori", ["あ"], "", "x.wav")
        self.assertEqual(caught.exception.code, "unset")
        self.assertIn("Irodori-TTS folder is not set", str(caught.exception))
        self.assertEqual(manager.status(), ("unloaded", None))


class FakeLocal:
    """Engine に渡す偽物の Irodori。頼まれた内容を覚えて、wav の代わりのファイルを書く。"""

    def __init__(self):
        self.calls = []
        self.error = None
        self.ticks = 0
        self.closed = False

    def voice_name(self):
        return "my-voice.wav"

    def status(self):
        return "unloaded", None

    def synthesize(self, model, texts, caption, out_wav):
        self.calls.append((model, texts, caption))
        if self.error:
            raise self.error
        with open(out_wav, "wb") as f:
            f.write(b"wav")
        return {"load_sec": None, "gen_sec": 0.1}

    def tick(self):
        self.ticks += 1

    def shutdown(self):
        self.closed = True


class EngineTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.fish, self.played = [], []
        self.local = FakeLocal()

        def tts(text, out_path, model, voice):
            self.fish.append((text, model, voice))
            with open(out_path, "wb") as f:
                f.write(b"opus")

        def player(path, get_volume, stop_event):
            with open(path, "rb") as f:
                self.played.append(f.read())
            return "played"

        def to_opus(src, dest):
            with open(src, "rb") as f, open(dest, "wb") as out:
                out.write(b"opus:" + f.read())

        patcher = mock.patch.object(eng, "to_opus", to_opus)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.engine = eng.Engine(base=self.tmp.name, tts=tts, player=player, local_tts=self.local)

    def drain(self):
        while self.engine._step():
            pass

    def log_text(self):
        with open(os.path.join(self.tmp.name, "logs", "app.log"), encoding="utf-8") as f:
            return f.read()

    def test_defaults_and_settings_file(self):
        s = self.engine.settings
        self.assertEqual((s["irodori_dir"], s["irodori_ref_wav"], s["irodori_keep_min"]), ("", "", 10))
        example_path = os.path.join(ROOT, "settings.example.json")
        if os.path.exists(example_path):  # 見本には、個人の場所を書かない
            with open(example_path, encoding="utf-8") as f:
                example = json.load(f)
            self.assertEqual(set(example), set(eng.DEFAULT_SETTINGS))
            self.assertEqual((example["irodori_dir"], example["irodori_ref_wav"], example["irodori_keep_min"]),
                             ("", "", irodori.KEEP_DEFAULT))
        self.engine.update_settings(irodori_dir="D:/somewhere/Irodori-TTS", irodori_ref_wav="D:/v.wav",
                                    irodori_keep_min=-1)
        again = eng.Engine(base=self.tmp.name, local_tts=FakeLocal()).settings
        self.assertEqual((again["irodori_dir"], again["irodori_ref_wav"], again["irodori_keep_min"]),
                         ("D:/somewhere/Irodori-TTS", "D:/v.wav", -1))

    def test_irodori_model_in_a_message_is_made_locally(self):
        self.engine.enqueue({"text": "[明るく]できたよ！", "model": "irodori-pdd4", "voice": "fish-voice-1"})
        self.drain()
        self.assertEqual(self.fish, [])  # Fish Audio には送らない
        self.assertEqual(self.local.calls,
                         [("irodori-pdd4", ["できたよ！"], "明るく、" + irodori.EMOTION_SUFFIX)])
        self.assertEqual(self.played, [b"opus:wav"])
        h = self.engine.history[-1]
        self.assertEqual((h["status"], h["model"], h["reference_id"]), ("played", "irodori-pdd4", "my-voice.wav"))
        self.assertIsNotNone(h["gen_sec"])  # 所要時間も、今までどおり残る
        self.assertEqual(h["text"], "[明るく]できたよ！")  # 履歴には原文のまま
        self.assertEqual(os.listdir(self.engine.cache_dir), [h["audio"]])  # 途中の wav は残さない
        self.assertIn("style caption", self.log_text())

    def test_irodori_as_the_configured_model(self):
        self.engine.update_settings(tts_model="irodori")
        self.engine.enqueue({"text": "設定のモデルで読むよ。"})
        self.drain()
        self.assertEqual(self.local.calls, [("irodori", ["設定のモデルで読むよ。"], irodori.PLAIN_CAPTION)])
        self.assertEqual(self.fish, [])

    def test_fish_audio_is_unchanged(self):
        self.engine.enqueue({"text": "[明るく]フィッシュで読むよ。", "voice": "fish-voice-1"})
        self.drain()
        self.assertEqual(self.fish, [("[明るく]フィッシュで読むよ。", "drama-3", "fish-voice-1")])  # タグはそのまま
        self.assertEqual(self.local.calls, [])
        self.assertEqual(self.played, [b"opus"])

    def test_failure_is_recorded_and_fish_still_works(self):
        self.local.error = irodori.IrodoriError("unset", "Irodori-TTS folder is not set")
        self.engine.enqueue({"text": "ローカルで", "model": "irodori"})
        self.drain()
        self.engine.enqueue({"text": "フィッシュで"})
        self.drain()
        first, second = self.engine.history[-2:]
        self.assertEqual((first["status"], first["model"]), ("failed", "irodori"))
        self.assertIsNotNone(first["gen_sec"])
        self.assertEqual((second["status"], second["model"]), ("played", "drama-3"))
        self.assertIn("speak failed: IrodoriError: Irodori-TTS folder is not set", self.log_text())
        self.assertEqual([n for n in os.listdir(self.engine.cache_dir) if n.endswith(".wav")], [])

    def test_only_tags_is_no_text(self):
        self.engine.enqueue({"text": "[明るく]", "model": "irodori"})
        self.drain()
        self.assertEqual(self.engine.history[-1]["status"], "no_text")
        self.assertEqual(self.local.calls, [])

    def test_regenerate_a_fish_row_with_irodori_and_back(self):
        self.engine.enqueue({"text": "もう一度読むよ。", "voice": "fish-voice-1"})
        self.drain()
        src = self.engine.history[-1]
        self.engine.replay_with_model(src["id"], "irodori-pdd2", "fish-voice-2")
        self.drain()
        made = self.engine.history[-1]
        self.assertEqual((made["model"], made["reference_id"], made["req_voice"], made["regen_of"]),
                         ("irodori-pdd2", "my-voice.wav", None, src["id"]))
        self.assertEqual(len(self.local.calls), 1)
        # Fish Audio の声の ID は、Irodori では使わないので、リストにも足さない
        self.assertNotIn("fish-voice-2", [v["id"] for v in self.engine.voice_list()])
        # 同じ文・同じモデル・同じ参照音声なら、残っている音声を使う
        count = len(self.engine.history)
        self.engine.replay_with_model(src["id"], "irodori-pdd2")
        self.drain()
        self.assertEqual((len(self.engine.history), len(self.local.calls)), (count, 1))
        # Irodori で作った行を Fish Audio のモデルで作り直すとき、参照音声の名前を声の ID として送らない
        self.engine.replay_with_model(made["id"], "s3-pro-free")
        self.drain()
        self.assertEqual(self.fish[-1], ("もう一度読むよ。", "s3-pro-free", self.engine.settings["tts_reference_id"]))

    def test_tick_and_shutdown_reach_the_manager(self):
        self.engine.start()
        deadline = time.time() + 5
        while not self.local.ticks and time.time() < deadline:
            time.sleep(0.05)
        self.engine.shutdown()
        self.assertTrue(self.local.ticks)
        self.assertTrue(self.local.closed)

    def test_a_real_manager_is_made_but_nothing_is_started(self):
        engine = eng.Engine(base=os.path.join(self.tmp.name, "other"))
        self.assertIsInstance(engine.irodori, irodori.Irodori)
        self.assertEqual(engine.irodori.status(), ("unloaded", None))
        self.assertIsNone(engine.irodori._worker)
        self.assertEqual(engine.irodori.worker_count(), 0)
        self.assertEqual(engine.status()["irodori"], {"state": "unloaded", "pattern": None})


class WindowTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.local = FakeLocal()
        self.local.problem = lambda: self.problem
        self.local.keep_minutes = lambda: self.engine.settings["irodori_keep_min"]
        self.local.last_error = ""
        self.local.released = 0
        self.problem = "unset"
        self.engine = eng.Engine(base=self.tmp.name, tts=lambda *a: None, player=lambda *a: "played",
                                 local_tts=self.local)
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

    def test_models_are_in_every_model_list(self):
        names = [name for name, _note in appmod.MODEL_PRESETS]
        for name in irodori.MODELS:
            self.assertIn(name, names)
        for combo in (self.app.model_combo, self.app.regen_combo):
            self.assertEqual(len(combo.cget("values")), len(names))
        for lang in i18n.LANGUAGES:
            for _name, note in appmod.MODEL_PRESETS:
                if note:
                    self.assertTrue(i18n.STRINGS[note][lang])

    def test_state_line(self):
        for lang in i18n.LANGUAGES:
            self.engine.update_settings(language=lang)
            self.problem = "unset"
            self.app.show_irodori()
            self.assertEqual(self.app.irodori_status.get(), i18n.t("irodori.status.unset"))
            self.problem = None
            self.app.show_irodori()
            self.assertEqual(self.app.irodori_status.get(), i18n.t("irodori.status.unloaded"))
            self.local.status = lambda: ("loading", "irodori-pdd4")
            self.app.show_irodori()
            self.assertEqual(self.app.irodori_status.get(), i18n.t("irodori.status.loading", model="irodori-pdd4"))
            self.local.status = lambda: ("resident", "irodori-pdd4")
            self.app.show_irodori()
            self.assertIn("irodori-pdd4", self.app.irodori_status.get())
            self.assertEqual(self.app.irodori_status.get(), i18n.t("irodori.status.resident", model="irodori-pdd4"))
            self.local.status = lambda: ("unloaded", None)

    def test_keep_time_choices_are_saved(self):
        self.app.show_irodori()
        self.assertEqual(self.app.keep_values, [0, 5, 10, 30, 60, -1])
        self.assertEqual(self.app.irodori_keep.get(), i18n.t("irodori.keep.min", n="10"))
        self.app.irodori_keep.current(5)
        self.app.on_irodori_keep()
        self.assertEqual(self.engine.settings["irodori_keep_min"], -1)
        self.app.irodori_keep.current(0)
        self.app.on_irodori_keep()
        with open(self.engine.settings_path, encoding="utf-8") as f:
            self.assertEqual(json.load(f)["irodori_keep_min"], 0)
        # settings.json に手で書いた、一覧に無い値も出る
        self.engine.update_settings(irodori_keep_min=1)
        self.app.show_irodori()
        self.assertEqual(self.app.keep_values, [0, 1, 5, 10, 30, 60, -1])
        self.assertEqual(self.app.irodori_keep.get(), i18n.t("irodori.keep.min", n="1"))

    def test_release_button_and_state_event(self):
        self.local.release = lambda: setattr(self.local, "released", self.local.released + 1)
        self.app.on_irodori_release()
        deadline = time.time() + 5
        while not self.local.released and time.time() < deadline:
            time.sleep(0.02)
        self.assertEqual(self.local.released, 1)
        self.local.status = lambda: ("resident", "irodori")
        self.engine.events.put(("irodori",))
        self.root.after_cancel(self.app._poll_job)
        self.app.poll()
        self.assertIn("irodori", self.app.irodori_status.get())

    def test_paths_and_last_error_are_shown(self):
        self.app.show_irodori()
        self.assertEqual(self.app.irodori_dir.get(), i18n.t("irodori.no_dir"))
        self.assertEqual(self.app.irodori_ref.get(), i18n.t("irodori.no_ref"))
        self.engine.update_settings(irodori_dir="D:/x/Irodori-TTS", irodori_ref_wav="D:/x/v.wav")
        self.local.last_error = "Irodori could not load irodori"
        self.app.show_irodori()
        self.assertEqual((self.app.irodori_dir.get(), self.app.irodori_ref.get()), ("D:/x/Irodori-TTS", "D:/x/v.wav"))
        self.assertIn("Irodori could not load irodori", self.app.irodori_error.cget("text"))

    def test_applying_an_irodori_model_that_cannot_run_says_so(self):
        self.app.model.set("irodori-pdd4")
        self.app.on_voice_apply()
        self.assertEqual(self.engine.settings["tts_model"], "irodori-pdd4")
        self.assertEqual(self.app.voice_note.cget("text"), i18n.t("note.irodori_unavailable"))
        self.problem = None
        self.app.on_voice_apply()
        self.assertEqual(self.app.voice_note.cget("text"), i18n.t("note.applied"))

    def test_resident_size_is_appended_to_the_state_line_and_to_get_status(self):
        self.local.status = lambda: ("resident", "irodori-mf-int8")
        self.problem = None
        self.local.resident_size = lambda: None
        self.app.show_irodori()
        plain = i18n.t("irodori.status.resident", model="irodori-mf-int8")
        self.assertEqual(self.app.irodori_status.get(), plain)  # 測れないときは、何も足さない
        self.assertEqual(self.engine.status()["irodori"], {"state": "resident", "pattern": "irodori-mf-int8"})
        self.local.resident_size = lambda: {"bytes": 3435973836, "kind": "vram"}
        for lang, words in (("ja", "・VRAM 約3.20 GiB"), ("en", ", about 3.20 GiB of VRAM")):
            self.engine.update_settings(language=lang)
            self.app.show_irodori()
            self.assertEqual(self.app.irodori_status.get(),
                             i18n.t("irodori.status.resident", model="irodori-mf-int8") + words)
        self.assertEqual(self.engine.status()["irodori"], {
            "state": "resident", "pattern": "irodori-mf-int8", "resident_gib": 3.2, "resident_kind": "vram"})
        self.local.resident_size = lambda: {"bytes": 1932735283, "kind": "memory"}
        self.app.show_irodori()
        self.assertTrue(self.app.irodori_status.get().endswith(", about 1.80 GiB of memory"))
        self.assertEqual(self.engine.status()["irodori"]["resident_gib"], 1.8)
        self.local.status = lambda: ("unloaded", None)  # 降ろしたら消える
        self.app.show_irodori()
        self.assertEqual(self.app.irodori_status.get(), i18n.t("irodori.status.unloaded"))
        for kind in ("vram", "memory"):
            for lang in i18n.LANGUAGES:
                self.assertIn("{gib}", i18n.STRINGS["irodori.size." + kind][lang])

    def test_voice_column_shows_the_reference_file_name(self):
        row = {"model": "irodori-pdd4", "reference_id": "my-voice.wav"}
        self.assertEqual(appmod.App.voice_label(row, {}), "my-voice")
        self.assertEqual(appmod.App.voice_label(dict(row, reference_id=""), {}), i18n.t("voice.default"))


if __name__ == "__main__":
    unittest.main()
