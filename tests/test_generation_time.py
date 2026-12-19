"""所要時間（受け取ってから音声ができるまで）の計測と、履歴の列のテスト。

生成と再生は偽物に差し替える。音は出ない。実際には待たず、生成に掛かった時間は時計を進めて作る。
"""
import json
import os
import sys
import tempfile
import time
import tkinter as tk
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import yomiage_tagvoice as appmod  # noqa: E402
import engine as eng  # noqa: E402
import i18n  # noqa: E402
import shared_folder as sf  # noqa: E402


class TwoDecimalsTest(unittest.TestCase):
    """時間の表示は、画面でもログでも小数2桁にそろえる。"""

    def test_log_lines(self):
        with tempfile.TemporaryDirectory() as tmp:
            def tts(text, out_path, model, voice):
                with open(out_path, "wb") as f:
                    f.write(b"fake")

            stops = []

            def player(path, get_volume, stop_event):
                return "stopped" if stops else "played"

            engine = eng.Engine(base=tmp, tts=tts, player=player)
            engine.enqueue({"text": "一つ目"})
            while engine._step():
                pass
            stops.append(True)
            engine.enqueue({"text": "二つ目"})
            while engine._step():
                pass
            with open(os.path.join(tmp, "logs", "app.log"), encoding="utf-8") as f:
                text = f.read()
        self.assertRegex(text, r"tts generated 4 bytes in \d+\.\d{2}s \(.*\); \d+\.\d{2}s since received\n")
        self.assertRegex(text, r"playback finished: \d+\.\d{2}s at volume")
        self.assertRegex(text, r"playback stopped by user after \d+\.\d{2}s\n")
        self.assertNotRegex(text, r"\d\.\d(\d{2,})?s\b")  # 1桁や3桁以上は無い

    def test_column(self):
        for sec, shown in ((0.32, "0.32"), (0.3, "0.30"), (12, "12.00"), (1.005, "1.00"), (0.317, "0.32")):
            for lang in i18n.LANGUAGES:
                i18n.set_language(lang)
                self.assertEqual(appmod.App.gen_time_label({"gen_sec": sec}), i18n.t("gen_time.sec", sec=shown))
                self.assertEqual(appmod.App.gen_time_label({"gen_sec": sec, "cached": True}),
                                 i18n.t("gen_time.then_cache", sec=shown))
        i18n.set_language(eng.DEFAULT_LANGUAGE)


class TimeCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.base = os.path.join(self.tmp.name, "app")
        os.makedirs(self.base)
        self.skew = 0.0  # 時計を何秒進めているか
        real = time.time
        patcher = mock.patch.object(time, "time", lambda: real() + self.skew)
        patcher.start()
        self.addCleanup(patcher.stop)
        self.gen_takes = 2.0
        self.play_takes = 100.0  # 再生の長さ。生成したその行の所要時間には入らないはず
        self.tts_error = self.play_error = None
        self.engine = self.make()

    def make(self):
        def tts(text, out_path, model, voice):
            self.skew += self.gen_takes
            if self.tts_error:
                raise self.tts_error
            with open(out_path, "wb") as f:
                f.write(b"fake")

        def player(path, get_volume, stop_event):
            if self.play_error:
                raise self.play_error
            self.skew += self.play_takes
            return "played"

        return eng.Engine(base=self.base, tts=tts, player=player)

    def drain(self):
        while self.engine._step():
            pass

    def put(self, name="a.json", age=0.0, **fields):
        """recv_text.py や手作業のように、queue\\ に直接ファイルを置く。"""
        path = os.path.join(self.engine.queue_dir, name)
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"text": "こんにちは", "category": "chat", **fields}, f)
        stamp = time.time() - age
        os.utime(path, (stamp, stamp))

    def last(self):
        return self.engine.history[-1]

    def assertSec(self, entry, expected):
        self.assertIsNotNone(entry.get("gen_sec"))
        self.assertAlmostEqual(entry["gen_sec"], expected, delta=0.9)  # 実際の処理時間の分の余裕


class MeasureTest(TimeCase):
    def test_ws_and_http_are_timed_from_arrival_to_finished_audio(self):
        for source in ("ws", "http"):
            self.engine.enqueue({"text": "a"}, "192.0.2.1", source=source)
            os.utime(self.engine._pending_files()[0], (time.time(),) * 2)  # 置いた時刻も、進めた時計に合わせる
            self.skew += 3  # キューで待った時間
            self.drain()
            self.assertEqual(self.last()["source"], source)
            self.assertSec(self.last(), 5)

    def test_queue_folder_is_timed_from_when_the_file_was_written(self):
        self.put(age=4)
        self.drain()
        self.assertSec(self.last(), 6)

    def test_waiting_for_the_message_before_counts(self):
        self.put("a.json")
        self.put("b.json")
        self.drain()
        first, second = self.engine.history
        self.assertSec(first, 2)
        self.assertSec(second, 104)  # 前の生成 2 + 前の再生 100 + 自分の生成 2

    def test_shared_folder_is_timed_from_when_the_app_picked_the_file_up(self):
        folder = os.path.join(self.tmp.name, "drive")
        os.makedirs(folder)
        path = os.path.join(folder, "m.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"text": "a"}, f)
        os.utime(path, (time.time() - 300,) * 2)  # 同期に5分掛かった
        self.assertEqual(sf.SharedFolder(self.engine).scan(folder), 1)
        self.skew += 3
        self.drain()
        self.assertEqual(self.last()["source"], "shared")
        self.assertSec(self.last(), 5)

    def test_a_received_time_that_makes_no_sense_is_ignored(self):
        for bad in ("soon", True, None, 0, -1, float("nan"), 1e12, []):
            self.put(age=1, received_at=bad)
            self.drain()
            self.assertSec(self.last(), 3)

    def test_text_written_in_the_app_is_timed_from_the_button(self):
        self.engine.compose("a", "chat")
        self.skew += 3
        self.drain()
        self.assertSec(self.last(), 5)

    def test_clock_set_back_never_gives_a_negative_time(self):
        self.put()
        self.gen_takes = -60
        self.drain()
        self.assertEqual(self.last()["gen_sec"], 0)

    def test_time_is_saved_and_survives_a_restart(self):
        self.put()
        self.drain()
        self.assertEqual(self.make().history[-1]["gen_sec"], self.last()["gen_sec"])
        self.assertSec(self.make().history[-1], 2)

    def test_rows_that_made_no_audio_have_no_time(self):
        self.engine.update_settings(categories={"chat": False})
        self.put()
        self.drain()
        self.assertEqual(self.last()["status"], "filtered")
        self.engine.update_settings(enabled=False)
        self.put()
        self.drain()
        self.assertEqual(self.last()["status"], "discarded_off")
        self.engine.update_settings(enabled=True, categories={"chat": True})
        self.put(text="https://example.com/")
        self.drain()
        self.assertEqual(self.last()["status"], "no_text")
        self.engine.run_command({"command": "set_volume", "value": 50}, "ws")
        for h in self.engine.history:
            self.assertIsNone(h.get("gen_sec"), h["status"])
            self.assertFalse(h.get("cached"), h["status"])

    def test_failed_generation_keeps_the_time_until_it_failed(self):
        self.tts_error = RuntimeError("Fish Audio HTTP 500")
        self.put()
        self.drain()
        self.assertEqual(self.last()["status"], "failed")
        self.assertSec(self.last(), 2)

    def test_failed_playback_keeps_the_generation_time(self):
        self.play_error = RuntimeError("no device")
        self.put()
        self.drain()
        self.assertEqual(self.last()["status"], "failed")
        self.assertSec(self.last(), 2)


class ReplayTest(TimeCase):
    def setUp(self):
        super().setUp()
        self.put()
        self.drain()
        self.row = self.last()

    def test_replay_from_the_cache_is_marked_and_keeps_the_original_time(self):
        self.assertFalse(self.row.get("cached"))
        before = self.row["gen_sec"]
        self.skew += 50
        self.engine.replay(self.row["id"])
        self.drain()
        self.assertEqual(self.row["gen_sec"], before)
        self.assertIs(self.row["cached"], True)
        self.assertIs(self.make().history[-1]["cached"], True)

    def test_replay_after_the_cache_is_gone_is_timed_from_the_button(self):
        self.engine.replay(self.row["id"])
        self.drain()
        os.remove(self.engine.audio_path(self.row["id"]))
        self.skew += 50
        self.gen_takes = 7
        self.engine.replay(self.row["id"])
        self.skew += 1
        self.drain()
        self.assertSec(self.row, 8)
        self.assertFalse(self.row["cached"])

    def test_filtered_row_gets_a_time_once_it_is_played(self):
        self.engine.update_settings(categories={"chat": False})
        self.put()
        self.drain()
        self.skew += 50
        self.engine.replay(self.last()["id"])
        self.drain()
        self.assertEqual(self.last()["status"], "played")
        self.assertSec(self.last(), 2)

    def test_another_model_is_timed_on_its_own_row_then_reused(self):
        self.skew += 50
        self.gen_takes = 4
        self.engine.replay_with_model(self.row["id"], "m2")
        self.skew += 1
        self.drain()
        made = self.last()
        self.assertEqual(made["regen_of"], self.row["id"])
        self.assertSec(made, 5)
        self.assertFalse(made.get("cached"))
        self.engine.replay_with_model(self.row["id"], "m2")
        self.drain()
        self.assertIs(self.last(), made)  # 行は増えない
        self.assertSec(made, 5)
        self.assertIs(made["cached"], True)
        self.assertFalse(self.row.get("cached"))


class ColumnTest(TimeCase):
    def setUp(self):
        super().setUp()
        self.engine.update_settings(language="ja")
        try:
            self.root = tk.Tk()
        except tk.TclError as e:
            self.skipTest(f"no display: {e}")
        self.addCleanup(self.root.destroy)
        self.app = appmod.App(self.root, self.engine, None, None)
        self.addCleanup(lambda: self.root.after_cancel(self.app._poll_job))
        self.root.update()

    def add(self, status="played", **fields):
        entry = self.engine._add_history("本文", "chat", status, "ws")
        entry.update(fields)
        return entry["id"]

    def test_column_in_both_languages(self):
        rows = [self.add(gen_sec=2.34), self.add(gen_sec=125.0), self.add(gen_sec=2.34, cached=True),
                self.add(cached=True), self.add("filtered"), self.add("discarded_off"),
                self.add("failed", gen_sec=1.0), self.add("failed"), self.add("generating"),
                self.engine._add_history("stop", "", "command_done", "ws", kind="command")["id"]]
        old = self.add()
        self.engine.history[-1].pop("gen_sec", None)  # この列ができる前の行
        self.engine.history[-1].pop("cached", None)
        for lang, shown in (
            ("ja", ["2.34秒", "125.00秒", "2.34秒 → キャッシュ", "キャッシュ", "—", "—", "1.00秒", "—", "—", "—", "—"]),
            ("en", ["2.34s", "125.00s", "2.34s → cache", "Cache", "—", "—", "1.00s", "—", "—", "—", "—"]),
        ):
            self.engine.update_settings(language=lang)
            self.app.rebuild()
            tree = self.app.tree
            self.assertEqual([tree.set(r, "gen_time") for r in rows + [old]], shown)
            self.assertEqual(tree.heading("gen_time", "text"), i18n.STRINGS["col.gen_time"][lang])
        # 隣の列の値がずれていない。失敗は状態の列で分かる
        self.assertEqual(tree.set(rows[6], "status"), "Failed")
        self.assertEqual(tree.set(rows[0], "text"), "本文")

    def test_widest_usual_value_and_heading_fit_the_column(self):
        from tkinter import font
        cell = font.nametofont("TkDefaultFont", root=self.root)
        for lang in ("ja", "en"):
            self.engine.update_settings(language=lang)
            self.app.rebuild()
            width = self.app.tree.column("gen_time", "width")
            widest = self.app.gen_time_label({"gen_sec": 888.8, "cached": True})
            for text in (widest, i18n.t("col.gen_time")):
                self.assertLessEqual(cell.measure(text) + 8, width, text)

    def test_column_grows_with_a_wider_font(self):
        """Mac のように既定のフォントが大きいと、決め打ちの幅 120 には収まらない。幅はフォントの実測から決める。"""
        from tkinter import font
        cell = font.nametofont("TkDefaultFont", root=self.root)
        size = cell.cget("size")
        self.addCleanup(lambda: cell.configure(size=size))
        cell.configure(size=abs(size) * 2)
        for lang in ("ja", "en"):
            self.engine.update_settings(language=lang)
            self.app.rebuild()
            width = self.app.tree.column("gen_time", "width")
            widest = self.app.gen_time_label({"gen_sec": 888.8, "cached": True})
            self.assertGreater(cell.measure(widest), 120)  # 元の幅では足りない大きさで試している
            for text in (widest, i18n.t("col.gen_time")):
                self.assertLessEqual(cell.measure(text) + 8, width, text)

    def test_column_is_never_narrower_than_before(self):
        self.assertGreaterEqual(self.app.tree.column("gen_time", "width"), 120)


if __name__ == "__main__":
    unittest.main()
