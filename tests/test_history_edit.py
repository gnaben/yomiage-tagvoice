"""履歴の編集・今すぐ読み上げる・送り手の任意項目（title / from / meta）のテスト。

Fish と再生は偽物に差し替える。音は出ない。
実行: python -m unittest discover tests -v
"""
import json
import os
import sys
import tempfile
import tkinter as tk
import unittest

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import engine as eng  # noqa: E402
import i18n  # noqa: E402
import shared_folder  # noqa: E402
import yomiage_tagvoice as appmod  # noqa: E402


class OptionalFieldsTest(unittest.TestCase):
    """normalize_message の title / from / meta。"""

    def test_valid_fields_are_kept(self):
        out = eng.normalize_message({
            "text": "hi", "title": "Build  result\n(nightly)", "from": " agent-1 ",
            "meta": {"job": 42, "tags": ["a", "b"], "nested": {"ok": True}},
        })
        self.assertEqual(out["title"], "Build result (nightly)")  # 空白と改行は1つの空白に
        self.assertEqual(out["from"], "agent-1")
        self.assertEqual(out["meta"], {"job": 42, "tags": ["a", "b"], "nested": {"ok": True}})

    def test_absent_fields_stay_absent(self):
        out = eng.normalize_message({"text": "hi", "category": "chat"})
        for key in ("title", "from", "meta"):
            self.assertNotIn(key, out)

    def test_wrong_types_are_ignored_without_an_error(self):
        for bad in (1, 1.5, True, None, ["x"], {"x": 1}):
            out = eng.normalize_message({"text": "hi", "title": bad, "from": bad})
            self.assertNotIn("title", out, bad)
            self.assertNotIn("from", out, bad)
        for bad in ("text", 1, True, None, ["x"], [{"x": 1}]):
            self.assertNotIn("meta", eng.normalize_message({"text": "hi", "meta": bad}), bad)
        # ほかの項目は、任意項目がだめでもそのまま通る
        out = eng.normalize_message({"text": "hi", "category": "chat", "model": "s3-pro", "title": 5, "meta": "x"})
        self.assertEqual((out["text"], out["category"], out["model"]), ("hi", "chat", "s3-pro"))

    def test_blank_strings_are_ignored(self):
        out = eng.normalize_message({"text": "hi", "title": "  \n ", "from": ""})
        self.assertNotIn("title", out)
        self.assertNotIn("from", out)

    def test_title_and_from_are_cut_at_their_limits(self):
        out = eng.normalize_message({"text": "hi", "title": "t" * 500, "from": "f" * 500})
        self.assertEqual(out["title"], "t" * eng.TITLE_MAX)
        self.assertEqual(out["from"], "f" * eng.SENDER_MAX)
        self.assertEqual((eng.TITLE_MAX, eng.SENDER_MAX, eng.META_MAX), (200, 64, 2000))

    def test_meta_over_the_limit_is_ignored(self):
        fits = {"k": "x" * (eng.META_MAX - len(json.dumps({"k": ""})))}
        self.assertEqual(len(json.dumps(fits, ensure_ascii=False)), eng.META_MAX)
        self.assertEqual(eng.normalize_message({"text": "hi", "meta": fits})["meta"], fits)
        over = {"k": fits["k"] + "x"}
        self.assertNotIn("meta", eng.normalize_message({"text": "hi", "meta": over}))

    def test_meta_is_measured_in_characters_not_bytes(self):
        meta = {"k": "あ" * 1000}
        self.assertEqual(eng.normalize_message({"text": "hi", "meta": meta})["meta"], meta)

    def test_shared_folder_check_keeps_and_tolerates_them(self):
        msg, _key, _id = shared_folder.check_message(
            {"text": "hi", "title": "T", "from": "me", "meta": {"a": 1}}, "a.json")
        self.assertEqual((msg["title"], msg["from"], msg["meta"]), ("T", "me", {"a": 1}))
        msg, _key, _id = shared_folder.check_message({"text": "hi", "title": 1, "from": [], "meta": "x"}, "b.json")
        for key in ("title", "from", "meta"):
            self.assertNotIn(key, msg)


class EngineCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(i18n.set_language, i18n.language())
        self.spoken = []
        self.played = []

        def tts(text, out_path, model, voice):
            self.spoken.append(text)
            with open(out_path, "wb") as f:
                f.write(b"fake")

        def player(path, get_volume, stop_event):
            self.played.append(os.path.basename(path))
            return "played"

        self.tts, self.player = tts, player
        self.engine = eng.Engine(base=self.tmp.name, tts=tts, player=player)

    def drain(self):
        while self.engine._step():
            pass

    def saved_history(self):
        with open(self.engine.history_path, encoding="utf-8") as f:
            return json.load(f)

    def send(self, msg, source="ws"):
        self.engine.enqueue(msg, "192.0.2.7", source=source)
        self.drain()
        return self.engine.history[-1]


class HistoryFieldsTest(EngineCase):
    def test_fields_are_saved_in_history_for_each_route(self):
        for source in ("ws", "http", "shared"):
            entry = self.send({"text": "hi", "title": "T", "from": "agent", "meta": {"n": 1}}, source)
            self.assertEqual((entry["source"], entry["title"], entry["from"], entry["meta"]),
                             (source, "T", "agent", {"n": 1}))
        saved = self.saved_history()
        self.assertEqual(saved[-1]["meta"], {"n": 1})

    def test_fields_are_none_when_not_sent(self):
        entry = self.send({"text": "hi"})
        self.assertEqual((entry["title"], entry["from"], entry["meta"]), (None, None, None))
        self.assertEqual(entry["status"], "played")
        self.assertEqual(self.spoken, ["hi"])  # 読み上げるのは本文だけ

    def test_title_is_not_spoken(self):
        self.send({"text": "body", "title": "heading", "from": "agent"})
        self.assertEqual(self.spoken, ["body"])

    def test_queue_file_fields_are_checked_again(self):
        # queue\ に直接置かれたファイルは normalize_message を通らない
        path = os.path.join(self.engine.queue_dir, "a.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"text": "hi", "title": 7, "from": "x" * 100, "meta": ["no"]}, f)
        self.drain()
        entry = self.engine.history[-1]
        self.assertEqual((entry["title"], entry["from"], entry["meta"]), (None, "x" * 64, None))

    def test_filtered_and_discarded_rows_keep_the_fields(self):
        self.engine.update_settings(categories={"chat": False})
        entry = self.send({"text": "hi", "category": "chat", "title": "T"})
        self.assertEqual((entry["status"], entry["title"]), ("filtered", "T"))
        self.engine.update_settings(enabled=False)
        entry = self.send({"text": "hi", "from": "agent"})
        self.assertEqual((entry["status"], entry["from"]), ("discarded_off", "agent"))

    def test_regenerated_row_carries_the_fields(self):
        src = self.send({"text": "hi", "title": "T", "from": "agent", "meta": {"n": 1}})
        self.engine.replay_with_model(src["id"], "s3-pro")
        self.drain()
        new = self.engine.history[-1]
        self.assertEqual((new["regen_of"], new["title"], new["from"], new["meta"]),
                         (src["id"], "T", "agent", {"n": 1}))


class EditEntryTest(EngineCase):
    def test_first_edit_keeps_the_original_and_later_edits_do_not_overwrite_it(self):
        entry = self.send({"text": "first", "category": "chat"})
        self.assertNotIn("edited", entry)
        self.assertTrue(self.engine.edit_entry(entry["id"], text="second", category="question"))
        self.assertEqual((entry["text"], entry["category"]), ("second", "question"))
        self.assertIs(entry["edited"], True)
        self.assertRegex(entry["edited_at"], r"^\d{4}-\d\d-\d\d \d\d:\d\d:\d\d$")
        self.assertEqual((entry["original_text"], entry["original_category"]), ("first", "chat"))
        self.assertTrue(self.engine.edit_entry(entry["id"], text="third", category="alert"))
        self.assertEqual((entry["text"], entry["category"]), ("third", "alert"))
        self.assertEqual((entry["original_text"], entry["original_category"]), ("first", "chat"))
        saved = self.saved_history()[-1]
        self.assertEqual((saved["text"], saved["original_text"], saved["edited"]), ("third", "first", True))

    def test_nothing_changed_is_not_an_edit(self):
        entry = self.send({"text": "same", "category": "chat"})
        self.assertFalse(self.engine.edit_entry(entry["id"], text="same", category="chat", title=""))
        self.assertNotIn("edited", entry)
        self.assertNotIn("original_text", entry)

    def test_changed_text_drops_the_cached_audio(self):
        entry = self.send({"text": "old"})
        audio = self.engine.audio_path(entry["id"])
        self.assertTrue(os.path.exists(audio))
        self.engine.edit_entry(entry["id"], text="new")
        self.assertIsNone(entry["audio"])
        self.assertFalse(os.path.exists(audio))
        self.assertIsNone(self.engine.audio_path(entry["id"]))
        self.engine.replay(entry["id"])
        self.drain()
        self.assertEqual(self.spoken, ["old", "new"])  # 新しい本文で作り直す
        self.assertEqual((entry["status"], entry["edited"], entry["cached"]), ("played", True, False))

    def test_tag_or_title_only_keeps_the_cached_audio(self):
        entry = self.send({"text": "body", "category": "chat"})
        audio = entry["audio"]
        self.engine.edit_entry(entry["id"], category="report", title="A heading")
        self.assertEqual((entry["audio"], entry["title"], entry["category"]), (audio, "A heading", "report"))
        self.assertEqual((entry["original_text"], entry["original_category"]), ("body", "chat"))
        self.engine.replay(entry["id"])
        self.drain()
        self.assertEqual(self.spoken, ["body"])  # 残っていた音声を鳴らす
        self.assertIs(entry["cached"], True)

    def test_title_can_be_added_cleaned_and_removed(self):
        entry = self.send({"text": "body"})
        self.engine.edit_entry(entry["id"], title="  two\nlines " + "x" * 300)
        self.assertEqual(entry["title"], ("two lines " + "x" * 300)[:eng.TITLE_MAX])
        self.engine.edit_entry(entry["id"], title="")
        self.assertIsNone(entry["title"])

    def test_bad_edits_are_refused(self):
        entry = self.send({"text": "body", "category": "chat"})
        for kw in ({"text": "   "}, {"text": 5}, {"category": "no-such-tag"}):
            with self.assertRaises(ValueError):
                self.engine.edit_entry(entry["id"], **kw)
        with self.assertRaises(ValueError):
            self.engine.edit_entry("no-such-id", text="x")
        self.assertEqual((entry["text"], entry["category"]), ("body", "chat"))
        self.assertNotIn("edited", entry)

    def test_command_rows_cannot_be_edited(self):
        self.engine.run_command({"command": "set_volume", "value": 30}, "ws", "192.0.2.7")
        row = self.engine.history[-1]
        self.assertEqual(row["kind"], "command")
        with self.assertRaises(ValueError):
            self.engine.edit_entry(row["id"], text="x")
        self.assertNotIn("edited", row)

    def test_the_row_being_spoken_cannot_be_edited(self):
        entry = self.send({"text": "body"})
        seen = []

        def player(path, get_volume, stop_event):
            try:
                self.engine.edit_entry(entry["id"], text="changed while playing")
            except ValueError as e:
                seen.append(str(e))
            return "played"

        self.engine.player = player
        self.engine.replay(entry["id"])
        self.drain()
        self.assertEqual(seen, [i18n.t("err.edit_busy")])
        self.assertEqual(entry["text"], "body")
        self.assertTrue(self.engine.edit_entry(entry["id"], text="changed later"))  # 終われば編集できる

    def test_old_history_without_the_new_fields_loads_as_unedited(self):
        old = [{"id": "1-1", "time": "2026-12-01 10:00:00", "category": "chat", "source": "ws",
                "ip": None, "model": None, "reference_id": None, "text": "old row",
                "status": "フィルタ除外", "audio": None}]
        with open(self.engine.history_path, "w", encoding="utf-8") as f:
            json.dump(old, f, ensure_ascii=False)
        engine = eng.Engine(base=self.tmp.name, tts=self.tts, player=self.player)
        row = engine.history[0]
        self.assertEqual(row["status"], "filtered")
        self.assertFalse(row.get("edited"))
        self.assertTrue(engine.edit_entry("1-1", text="fixed", title="T"))
        self.assertEqual((row["original_text"], row["original_category"], row["title"]), ("old row", "chat", "T"))
        engine.replay("1-1")
        while engine._step():
            pass
        self.assertEqual((self.spoken, row["status"], row["edited"]), (["fixed"], "played", True))


class SpeakNowTest(EngineCase):
    """フィルタで落ちた行・OFF 中に破棄した行を、あとから声にする。"""

    def test_filtered_row_is_spoken_and_the_filter_is_left_alone(self):
        self.engine.update_settings(categories={"chat": False})
        entry = self.send({"text": "missed", "category": "chat"})
        self.assertEqual((entry["status"], self.spoken), ("filtered", []))
        self.engine.speak_now(entry["id"])
        self.drain()
        self.assertEqual((entry["status"], self.spoken), ("played", ["missed"]))
        self.assertIs(self.engine.settings["categories"]["chat"], False)  # 設定は変えない
        later = self.send({"text": "still filtered", "category": "chat"})
        self.assertEqual(later["status"], "filtered")

    def test_discarded_row_is_spoken_while_speech_is_off(self):
        self.engine.update_settings(enabled=False)
        entry = self.send({"text": "dropped"})
        self.assertEqual(entry["status"], "discarded_off")
        self.engine.speak_now(entry["id"])
        self.drain()
        self.assertEqual((entry["status"], self.spoken), ("played", ["dropped"]))
        self.assertIs(self.engine.settings["enabled"], False)

    def test_edit_then_speak_promotes_a_filtered_row_and_keeps_the_flag(self):
        self.engine.update_settings(categories={"chat": False, "question": False})
        entry = self.send({"text": "is this ok", "category": "chat"})
        self.engine.edit_entry(entry["id"], text="Is this OK?", category="question")
        self.engine.speak_now(entry["id"])
        self.drain()
        self.assertEqual(self.spoken, ["Is this OK?"])
        self.assertEqual((entry["status"], entry["category"], entry["edited"]), ("played", "question", True))
        self.assertEqual((entry["original_text"], entry["original_category"]), ("is this ok", "chat"))
        self.assertEqual(self.engine.settings["categories"]["question"], False)

    def test_command_rows_are_not_spoken(self):
        self.engine.run_command({"command": "set_volume", "value": 30}, "ws", "192.0.2.7")
        self.engine.speak_now(self.engine.history[-1]["id"])
        self.drain()
        self.assertEqual((self.spoken, self.played), ([], []))


class GuiHistoryEditTest(unittest.TestCase):
    def setUp(self):
        try:
            self.root = tk.Tk()
        except tk.TclError as e:
            self.skipTest(f"no display: {e}")
        self.addCleanup(self.destroy_root)
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.engine = eng.Engine(base=self.tmp.name, tts=None, player=None)  # エンジンは動かさない（音は出ない）
        self.addCleanup(i18n.set_language, i18n.language())
        self.app = appmod.App(self.root, self.engine, None, None)
        self.addCleanup(lambda: self.root.after_cancel(self.app._poll_job))
        self.root.withdraw()
        self.root.update()

    def destroy_root(self):
        try:
            self.root.destroy()
        except tk.TclError:
            pass

    def add(self, text="body", status="filtered", **kw):
        entry = self.engine._add_history(text, "chat", status, "ws", "192.0.2.7", **kw)
        self.sync()
        return entry

    def sync(self):
        self.root.after_cancel(self.app._poll_job)
        self.app.poll()
        self.root.update()

    def row(self, entry):
        return self.app.tree.item(entry["id"], "values")

    def select(self, entry):
        self.app.tree.selection_set(entry["id"])
        self.root.update()

    def detail(self):
        return self.app.detail.get("1.0", "end-1c")

    def menu_labels(self):
        menu = self.app.menu
        return [menu.entrycget(i, "label") for i in range(menu.index("end") + 1) if menu.type(i) == "command"]

    def queued(self):
        out = []
        while not self.engine._replays.empty():
            out.append(self.engine._replays.get_nowait()[1:])
        return out

    def test_title_shows_in_the_list_without_opening_the_row(self):
        plain = self.add("no title\nsecond line")
        titled = self.add("the body", title="Deploy")
        self.assertEqual(self.row(plain)[8], "no title second line")
        self.assertEqual(self.row(titled)[8], i18n.t("history.titled", title="Deploy", text="the body"))
        self.assertIn("Deploy", self.row(titled)[8])

    def test_detail_shows_title_sender_and_pretty_meta(self):
        entry = self.add("the body", title="Deploy", sender="agent-1", meta={"job": 42, "env": "prod"})
        self.select(entry)
        shown = self.detail()
        self.assertIn(i18n.t("detail.title", title="Deploy"), shown)
        self.assertIn(i18n.t("detail.from", sender="agent-1"), shown)
        self.assertIn("the body", shown)
        self.assertIn(json.dumps({"job": 42, "env": "prod"}, ensure_ascii=False, indent=2), shown)
        plain = self.add("only text")
        self.select(plain)
        self.assertEqual(self.detail(), "only text")

    def test_edit_button_follows_the_selection(self):
        self.assertEqual(str(self.app.edit_button.cget("state")), "disabled")
        entry = self.add()
        self.select(entry)
        self.assertEqual(str(self.app.edit_button.cget("state")), "normal")
        self.engine.refuse_command({"command": "stop"}, "shared")
        self.sync()
        command = self.engine.history[-1]
        self.select(command)
        self.assertEqual(str(self.app.edit_button.cget("state")), "disabled")
        self.app.open_entry_editor()
        self.assertIsNone(self.app.entry_editor)

    def test_menu_offers_edit_and_speak_now_except_on_command_rows(self):
        entry = self.add()
        self.app.fill_menu(entry)
        labels = self.menu_labels()
        for key in ("menu.replay", "menu.speak_now", "menu.regen", "menu.edit", "menu.copy", "menu.export"):
            self.assertIn(i18n.t(key), labels)
        self.assertEqual(self.app.menu.entrycget(self.app.export_index, "label"), i18n.t("menu.export"))
        self.engine.refuse_command({"command": "stop"}, "shared")
        self.app.fill_menu(self.engine.history[-1])
        labels = self.menu_labels()
        self.assertNotIn(i18n.t("menu.edit"), labels)
        self.assertNotIn(i18n.t("menu.speak_now"), labels)
        self.assertEqual(self.app.menu.entrycget(self.app.export_index, "label"), i18n.t("menu.export"))

    def test_saving_marks_the_row_and_shows_the_original(self):
        entry = self.add("before", title="Old title")
        self.select(entry)
        self.app.open_entry_editor()
        editor = self.app.entry_editor
        self.assertEqual(editor.text.get("1.0", "end-1c"), "before")
        self.assertEqual(editor.title.get(), "Old title")
        self.assertEqual(editor.category.get(), self.engine.category_label("chat"))
        editor.text.delete("1.0", "end")
        editor.text.insert("1.0", "after")
        editor.category_combo.current(editor.keys.index("question"))
        editor.title.set("New title")
        self.assertTrue(editor.save())
        self.sync()
        self.assertFalse(self.app.window_open(editor))
        self.assertEqual(self.queued(), [])  # 保存だけでは読み上げない
        self.assertEqual((entry["text"], entry["category"], entry["title"]), ("after", "question", "New title"))
        values = self.row(entry)
        self.assertEqual(values[1], self.engine.category_label("question"))
        self.assertEqual(values[7], i18n.t("status.edited_mark", status=i18n.t("status.filtered")))
        self.assertEqual(values[8], i18n.t("history.titled", title="New title", text="after"))
        shown = self.detail()  # 選んだままの行の詳細も、編集後の中身になる
        self.assertIn("after", shown)
        self.assertIn(i18n.t("detail.original", tag=self.engine.category_label("chat")), shown)
        self.assertIn("before", shown)

    def test_save_and_speak_queues_the_row_without_touching_the_filter(self):
        self.engine.update_settings(categories={"chat": False})
        entry = self.add("missed", status="filtered")
        self.app.open_entry_editor(entry["id"])
        self.assertTrue(self.app.entry_editor.save(speak=True))
        self.assertEqual(self.queued(), [(entry["id"], None)])  # 変更が無くても読み上げる
        self.assertNotIn("edited", entry)
        self.assertIs(self.engine.settings["categories"]["chat"], False)

    def test_empty_text_keeps_the_dialog_open(self):
        entry = self.add("body")
        self.app.open_entry_editor(entry["id"])
        editor = self.app.entry_editor
        editor.text.delete("1.0", "end")
        self.assertFalse(editor.save(speak=True))
        self.assertTrue(self.app.window_open(editor))
        self.assertEqual(editor.note.cget("text"), i18n.t("err.empty_text"))
        self.assertEqual((entry["text"], self.queued()), ("body", []))

    def test_speak_now_from_the_menu(self):
        entry = self.add("missed", status="discarded_off")
        self.select(entry)
        self.app.on_speak_now()
        self.assertEqual(self.queued(), [(entry["id"], None)])

    def test_double_click_still_replays(self):
        entry = self.add("body", status="played")
        self.select(entry)
        self.app.on_replay()
        self.assertEqual(self.queued(), [(entry["id"], None)])
        self.assertIsNone(self.app.entry_editor)

    def test_copy_text_copies_the_current_text_only(self):
        entry = self.add("body", title="T", sender="agent")
        self.select(entry)
        self.app.on_copy_text()
        self.assertEqual(self.root.clipboard_get(), "body")

    def test_dialog_survives_a_language_switch(self):
        entry = self.add("body")
        self.select(entry)
        self.app.open_entry_editor()
        editor = self.app.entry_editor
        editor.text.insert("end", " draft")
        editor.title.set("draft title")
        editor.category_combo.current(editor.keys.index("alert"))
        other = "ja" if self.engine.settings["language"] == "en" else "en"
        self.engine.update_settings(language=other)
        self.app.rebuild()
        self.root.update()
        again = self.app.entry_editor
        self.assertIsNot(again, editor)
        self.assertEqual(again.win.title(), i18n.STRINGS["edit.title"][other])
        self.assertEqual(again.snapshot(), {"id": entry["id"], "text": "body draft", "category": "alert",
                                           "title": "draft title"})
        self.assertEqual(entry["text"], "body")  # 保存するまでは変わらない


if __name__ == "__main__":
    unittest.main()
