"""声のリスト（自動登録・名前・削除・保存）と、声を変えた再生成のテスト。

Fish と再生は偽物に差し替える。音は出ず、通信もしない。画面のテストは、画面の無い環境では飛ばす。
"""
import json
import os
import sys
import tempfile
import tkinter as tk
import unittest
from unittest import mock

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)
import yomiage_tagvoice as appmod  # noqa: E402
import engine as eng  # noqa: E402
import i18n  # noqa: E402

LONG_A = "a1" * 16
LONG_B = "b2" * 16


class VoiceCase(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.addCleanup(i18n.set_language, i18n.language())
        self.made = []  # (model, voice)
        self.played = []
        self.engine = self.make()

    def make(self):
        def tts(_text, out_path, model, voice):
            self.made.append((model, voice))
            with open(out_path, "wb") as f:
                f.write(b"fake")

        def player(path, _get_volume, _stop_event):
            self.played.append(os.path.basename(path))
            return "played"

        return eng.Engine(base=self.tmp.name, tts=tts, player=player)

    def drain(self):
        while self.engine._step():
            pass

    def saved(self):
        with open(self.engine.settings_path, encoding="utf-8") as f:
            return json.load(f)

    def ids(self, engine=None):
        return [v["id"] for v in (engine or self.engine).voice_list()]

    def names(self):
        return {v["id"]: v["name"] for v in self.engine.voice_list()}

    def voices_events(self):
        return list(self.engine.events.queue).count(("voices",))


class VoiceListTest(VoiceCase):
    def test_voice_in_a_message_is_added_once_and_saved(self):
        before = self.ids()
        for _ in range(3):
            self.engine.enqueue({"text": "a", "voice": " v1 "})
        self.engine.enqueue({"text": "b", "voice": "v2"}, source="http")
        self.engine.enqueue({"text": "c"})
        self.drain()
        self.assertEqual(self.ids(), before + ["v1", "v2"])
        self.assertEqual(self.saved()["voice_list"], self.engine.voice_list())
        self.assertEqual(self.ids(self.make()), before + ["v1", "v2"])
        self.assertEqual(self.voices_events(), 2)

    def test_folder_files_and_messages_not_spoken_count_too(self):
        with open(os.path.join(self.engine.queue_dir, "a.json"), "w", encoding="utf-8") as f:
            json.dump({"text": "a", "voice": "v-folder"}, f)
        self.drain()
        self.engine.update_settings(categories={"chat": False})
        self.engine.enqueue({"text": "a", "category": "chat", "voice": "v-filtered"})
        self.drain()
        self.engine.update_settings(enabled=False)
        self.engine.enqueue({"text": "a", "voice": "v-off"})
        self.drain()
        self.assertEqual(self.ids()[-3:], ["v-folder", "v-filtered", "v-off"])

    def test_bad_voice_values_are_not_added(self):
        before = self.ids()
        for bad in ("", "  ", None, 5, ["v"], "x" * 101):
            self.assertFalse(self.engine.add_voice(bad))
        self.assertEqual(self.ids(), before)

    def test_message_voice_still_wins_over_the_setting(self):
        self.engine.update_settings(tts_reference_id="mine")
        self.engine.enqueue({"text": "a", "voice": "theirs"})
        self.drain()
        self.engine.enqueue({"text": "b"})
        self.drain()
        self.assertEqual([v for _, v in self.made], ["theirs", "mine"])
        self.assertEqual(self.engine.settings["tts_reference_id"], "mine")

    def test_voice_set_in_the_app_is_added(self):
        self.engine.update_settings(tts_reference_id="mine")
        self.engine.update_settings(tts_reference_id="mine", volume=5)
        self.engine.update_settings(tts_reference_id="")
        self.assertEqual(self.ids().count("mine"), 1)
        self.assertNotIn("", self.ids())
        self.assertEqual(self.voices_events(), 1)

    def test_names_are_saved_edited_and_survive_reuse(self):
        self.engine.add_voice("v1")
        self.assertEqual(self.names()["v1"], "")
        self.assertTrue(self.engine.rename_voice("v1", "  ラム\n "))
        self.assertEqual(self.names()["v1"], "ラム")
        self.engine.enqueue({"text": "a", "voice": "v1"})
        self.drain()
        self.assertEqual(self.make().voice_list(), self.engine.voice_list())
        self.assertEqual(self.names()["v1"], "ラム")
        self.engine.rename_voice("v1", "長" * 99)
        self.assertEqual(len(self.names()["v1"]), eng.VOICE_NAME_MAX)
        self.engine.rename_voice("v1", "")
        self.assertEqual(self.names()["v1"], "")
        self.assertFalse(self.engine.rename_voice("unknown", "x"))

    def test_remove_but_not_the_voice_in_use(self):
        self.engine.update_settings(tts_reference_id="mine")
        self.engine.add_voice("v1")
        self.assertTrue(self.engine.remove_voice("v1"))
        self.assertFalse(self.engine.remove_voice("v1"))
        self.assertFalse(self.engine.remove_voice("mine"))
        self.assertNotIn("v1", self.ids(self.make()))
        self.assertIn("mine", self.ids())

    def test_settings_from_an_older_version_keep_everything_and_gain_the_list(self):
        old = dict(self.engine.settings, tts_reference_id="mine", tts_model="m", ws_token="keepme", volume=12)
        del old["voice_list"]
        with open(self.engine.settings_path, "w", encoding="utf-8") as f:
            json.dump(old, f)
        self.make()
        new = self.saved()
        self.assertIn({"name": "", "id": "mine"}, new.pop("voice_list"))
        self.assertEqual(new, old)

    def test_hand_edited_list_is_cleaned(self):
        self.engine.update_settings(tts_reference_id="v1")
        data = self.saved()
        data["voice_list"] = [{"id": "v1", "name": "一"}, {"id": "v1", "name": "二"}, "junk", {"name": "no id"},
                              {"id": " v2 "}, {"id": "v3", "name": 5}, {"id": ""}]
        with open(self.engine.settings_path, "w", encoding="utf-8") as f:
            json.dump(data, f)
        self.assertEqual(self.make().voice_list(), [
            {"name": "一", "id": "v1"}, {"name": "", "id": "v2"}, {"name": "", "id": "v3"}])

    def test_list_has_a_limit_and_named_voices_are_never_pushed_out(self):
        self.engine.add_voice("keep")
        self.engine.rename_voice("keep", "残す")
        for i in range(eng.VOICE_LIST_MAX + 5):
            self.engine.add_voice(f"v{i}")
        self.assertEqual(len(self.ids()), eng.VOICE_LIST_MAX)
        self.assertIn("keep", self.ids())
        self.assertEqual(self.ids()[-1], f"v{eng.VOICE_LIST_MAX + 4}")

    def test_message_is_still_spoken_when_the_list_cannot_be_saved(self):
        self.engine.enqueue({"text": "a", "voice": "v1"})
        with mock.patch.object(self.engine, "add_voice", side_effect=PermissionError):
            self.drain()
        self.assertEqual(len(self.played), 1)

    def test_default_settings_are_not_shared_between_engines(self):
        default = json.dumps(eng.DEFAULT_SETTINGS["voice_list"])
        self.engine.add_voice("v1")
        self.assertEqual(json.dumps(eng.DEFAULT_SETTINGS["voice_list"]), default)

    def test_status_reply_does_not_hold_the_list(self):
        self.engine.add_voice("v-secret")
        self.engine.rename_voice("v-secret", "ないしょ")
        reply = json.dumps(self.engine.status(), ensure_ascii=False)
        self.assertNotIn("v-secret", reply)
        self.assertNotIn("ないしょ", reply)


class VoiceColumnLabelsTest(unittest.TestCase):
    def test_name_only_or_short_id_and_same_names_stay_apart(self):
        other = LONG_A[::-1]
        self.assertEqual(
            appmod.voice_column_labels([
                {"name": "ラム", "id": LONG_A}, {"name": "", "id": LONG_B}, {"name": "", "id": "v1"},
                {"name": "双子", "id": other}, {"name": "双子", "id": "v2"}]),
            {LONG_A: "ラム", LONG_B: "b2b2b2b2…", "v1": "v1", other: "双子 (1a1a1a1a…)", "v2": "双子 (v2)"})


class RegenerateWithVoiceTest(VoiceCase):
    def first(self, **msg):
        self.engine.enqueue(dict({"text": "こんにちは", "model": "m1", "voice": "v1"}, **msg))
        self.drain()
        return self.engine.history[0]["id"]

    def test_other_voice_generates_once_then_reuses_the_audio(self):
        first = self.first()
        self.engine.replay_with_model(first, "m1", "v2")
        self.engine.replay_with_model(first, "m1", "v2")  # 2回目は使い回す
        self.engine.replay_with_model(first, "m1", "v1")  # 元と同じ組み合わせも使い回す
        self.drain()
        self.assertEqual(self.made, [("m1", "v1"), ("m1", "v2")])
        h = self.engine.history
        self.assertEqual(len(h), 2)
        self.assertEqual((h[1]["reference_id"], h[1]["regen_of"], h[1]["text"]), ("v2", first, "こんにちは"))
        self.assertEqual(self.played, [h[0]["audio"], h[1]["audio"], h[1]["audio"], h[0]["audio"]])
        self.assertIn("v2", self.ids())
        self.assertNotEqual(self.engine.settings["tts_reference_id"], "v2")  # 設定は変わらない

    def test_same_voice_with_another_model_is_separate_audio(self):
        first = self.first()
        self.engine.replay_with_model(first, "m2", "v2")
        self.engine.replay_with_model(first, "m1", "v2")
        self.drain()
        self.assertEqual(self.made, [("m1", "v1"), ("m2", "v2"), ("m1", "v2")])

    def test_without_a_voice_the_original_voice_is_kept(self):
        first = self.first()
        self.engine.update_settings(tts_reference_id="changed")
        self.engine.replay_with_model(first, "m2")
        self.engine.replay_with_model(first, "m3", "  ")
        self.drain()
        self.assertEqual(self.made[1:], [("m2", "v1"), ("m3", "v1")])

    def test_original_made_with_the_fish_default_voice_keeps_it(self):
        self.engine.settings["tts_reference_id"] = ""
        first = self.first(voice=None)
        self.engine.update_settings(tts_reference_id="changed")
        self.engine.replay_with_model(first, "m2")
        self.drain()
        self.assertEqual(self.made, [("m1", ""), ("m2", "")])


class VoiceGuiTest(VoiceCase):
    def setUp(self):
        super().setUp()
        self.engine.update_settings(tts_reference_id=LONG_A, language="ja")
        self.engine.rename_voice(LONG_A, "ラム")
        self.engine.add_voice(LONG_B)
        try:
            self.root = tk.Tk()
        except tk.TclError as e:
            self.skipTest(f"no display: {e}")
        self.addCleanup(self.root.destroy)
        self.app = appmod.App(self.root, self.engine, None, None)
        self.addCleanup(lambda: self.root.after_cancel(self.app._poll_job))
        self.root.update()

    def poll(self):
        self.root.after_cancel(self.app._poll_job)
        self.app.poll()
        self.root.update()

    def pick(self, field, label):
        field.combo.current(list(field.combo.cget("values")).index(label))
        field.combo.event_generate("<<ComboboxSelected>>")
        self.root.update()

    def test_labels_show_the_name_first(self):
        self.assertEqual(
            appmod.voice_labels([{"name": "ラム", "id": LONG_A}, {"name": "", "id": LONG_B},
                                 {"name": "短い", "id": "v1"}, {"name": "ラム", "id": LONG_A[:8] + "z" * 24}]),
            [("ラム (a1a1a1a1…)", LONG_A), (LONG_B, LONG_B), ("短い (v1)", "v1"),
             (f"ラム ({LONG_A[:8]}{'z' * 24})", LONG_A[:8] + "z" * 24)])

    def test_picking_from_the_list_applies_at_once(self):
        app = self.app
        self.assertEqual(app.voice.get(), "ラム (a1a1a1a1…)")
        self.assertIn("ラム (a1a1a1a1…)", app.voice_field.combo.cget("values"))
        self.pick(app.voice_field, LONG_B)
        self.assertEqual(self.engine.settings["tts_reference_id"], LONG_B)
        self.pick(app.voice_field, "ラム (a1a1a1a1…)")
        self.assertEqual(self.engine.settings["tts_reference_id"], LONG_A)  # 表示ではなく ID が入る
        self.assertEqual(app.voice_note.cget("text"), i18n.t("note.applied"))

    def test_typed_id_name_empty_and_garbage(self):
        app = self.app
        app.voice.set(" new-id ")
        self.assertEqual(app.voice_note.cget("text"), i18n.t("note.unapplied"))
        app.on_voice_apply()
        self.assertEqual(self.engine.settings["tts_reference_id"], "new-id")
        self.poll()
        self.assertIn("new-id", app.regen_voice.combo.cget("values"))  # もう一方の一覧にも出る
        self.assertEqual(app.voice_note.cget("text"), i18n.t("note.applied"))  # 一言は消えない
        app.voice.set("ラム")
        app.on_voice_apply()
        self.assertEqual(self.engine.settings["tts_reference_id"], LONG_A)
        before = self.ids()
        for garbage in ("ラム (a1a1a1", "a1a1a1a1…", "x" * 101):
            app.voice.set(garbage)
            app.on_voice_apply()
            self.assertEqual(app.voice_note.cget("text"), i18n.t("note.voice_bad"))
        self.assertEqual(self.engine.settings["tts_reference_id"], LONG_A)
        self.assertEqual(self.ids(), before)
        app.voice.set("")
        app.on_voice_apply()
        self.assertEqual(self.engine.settings["tts_reference_id"], "")

    def test_new_voice_from_a_sender_appears_without_touching_what_is_typed(self):
        app = self.app
        app.voice.set("half typed")
        self.pick(app.regen_voice, LONG_B)
        self.engine.add_voice("from-sender")
        self.poll()
        for field in (app.voice_field, app.regen_voice):
            self.assertIn("from-sender", field.combo.cget("values"))
        self.assertEqual(app.voice.get(), "half typed")
        self.assertEqual(app.regen_voice.voice_id(), LONG_B)

    def test_replay_uses_the_chosen_voice_or_the_original(self):
        app = self.app
        with mock.patch.object(self.engine, "replay_with_model") as replay:
            app.on_regen()
            replay.assert_not_called()  # 行を選んでいない
            entry = self.engine._add_history("a", "chat", "played", "ws")
            app.refresh_history()
            app.tree.selection_set(entry["id"])
            app.regen_model.set("m1")
            self.assertEqual(app.regen_voice.var.get(), i18n.t("regen.same_voice"))
            app.on_regen()
            replay.assert_called_with(entry["id"], "m1", None)
            self.pick(app.regen_voice, "ラム (a1a1a1a1…)")
            app.on_regen()
            replay.assert_called_with(entry["id"], "m1", LONG_A)
            app.regen_voice.var.set("bad id")
            app.on_regen()
            self.assertEqual(replay.call_count, 2)
            self.assertEqual(app.regen_note.cget("text"), i18n.t("note.voice_bad"))

    def test_language_switch_keeps_the_fields(self):
        app = self.app
        app.open_voice_editor()
        app.voice.set("half typed")
        app.rebuild()
        self.assertEqual(app.voice.get(), "half typed")
        self.engine.update_settings(language="en")
        app.rebuild()
        self.assertEqual(app.regen_voice.var.get(), i18n.STRINGS["regen.same_voice"]["en"])
        self.assertEqual(app.regen_voice.voice_id(), "")
        self.pick(app.regen_voice, LONG_B)
        app.rebuild()
        self.assertEqual(app.regen_voice.voice_id(), LONG_B)
        self.assertTrue(app.window_open(app.voice_editor))

    def test_editor_renames_and_the_drop_downs_follow(self):
        app = self.app
        app.open_voice_editor()
        editor = app.voice_editor
        editor.rename()
        self.assertEqual(editor.note.cget("text"), i18n.t("voices.select"))
        self.pick(app.regen_voice, LONG_B)
        editor.tree.selection_set(LONG_B)
        self.root.update()
        editor.name.set("ナレーター")
        self.engine.add_voice("from-sender")  # 書いている途中に新しい声が届いても、消えない
        self.poll()
        self.assertEqual(editor.name.get(), "ナレーター")
        editor.rename()
        self.poll()
        self.assertEqual(self.names()[LONG_B], "ナレーター")
        self.assertEqual(app.regen_voice.var.get(), "ナレーター (b2b2b2b2…)")
        self.assertEqual(app.regen_voice.voice_id(), LONG_B)
        self.assertEqual(len([tip for tip in editor.tips if tip.current_text()]), 3)

    def add_row(self, **fields):
        """履歴に1行足す。値が ... の項目は、記録の無い古い履歴のように、項目ごと消す。"""
        entry = self.engine._add_history("本文", "chat", "played", "ws")
        for key, value in fields.items():
            if value is ...:
                del entry[key]
            else:
                entry[key] = value
        return entry["id"]

    def voice_cell(self, row):
        return self.app.tree.set(row, "voice")

    def test_history_shows_the_voice_of_each_row_in_both_languages(self):
        named = self.add_row(reference_id=LONG_A, model="m1")
        unnamed = self.add_row(reference_id=LONG_B)
        unlisted = self.add_row(reference_id="c3" * 16)
        default = self.add_row(reference_id="")
        not_made = self.add_row(reference_id=None, req_voice=LONG_A)
        old = self.add_row(reference_id=..., req_voice=..., model=...)
        command = self.engine._add_history("stop", "", "command_done", "ws", kind="command")["id"]
        for lang, word in (("ja", "既定"), ("en", "Default")):
            self.engine.update_settings(language=lang)
            self.app.rebuild()
            self.assertEqual(
                [self.voice_cell(r) for r in (named, unnamed, unlisted, default, not_made, old, command)],
                ["ラム", "b2b2b2b2…", "c3c3c3c3…", word, "—", "—", "—"])
            self.assertEqual(self.app.tree.heading("voice", "text"), i18n.STRINGS["col.voice"][lang])
        # 隣の列の値がずれていない
        self.assertEqual(self.app.tree.set(named, "model"), "m1")
        self.assertEqual(self.app.tree.set(named, "status"), i18n.t("status.played"))
        self.assertEqual(self.app.tree.set(named, "text"), "本文")

    def test_history_follows_renames_and_removals_without_losing_the_place(self):
        rows = [self.add_row(reference_id=LONG_B) for _ in range(60)]
        self.poll()
        tree = self.app.tree
        tree.selection_set(rows[30])
        tree.yview_moveto(0.5)
        self.root.update()
        place = tree.yview()
        saved = json.dumps(self.engine.history)
        for change, shown in ((lambda: self.engine.rename_voice(LONG_B, "ナレーター"), "ナレーター"),
                              (lambda: self.engine.rename_voice(LONG_B, "007"), "007"),
                              (lambda: self.engine.remove_voice(LONG_B), "b2b2b2b2…")):
            change()
            self.poll()
            self.assertEqual({str(self.voice_cell(r)) for r in rows}, {shown})
            self.assertEqual(tree.selection(), (rows[30],))
            self.assertEqual(tree.yview(), place)
        self.assertEqual(json.dumps(self.engine.history), saved)  # 変わるのは表示だけ

    def test_history_shows_the_voice_after_a_replay_in_another_voice(self):
        self.engine.enqueue({"text": "a", "voice": LONG_A})
        self.drain()
        self.engine.replay_with_model(self.engine.history[0]["id"], "m2", LONG_B)
        self.drain()
        self.poll()
        self.assertEqual([self.voice_cell(r) for r in self.app.tree.get_children()], ["b2b2b2b2…", "ラム"])

    def test_text_column_keeps_its_room(self):
        self.root.update()
        tree = self.app.tree
        others = sum(tree.column(c, "width") for c in tree["columns"] if c != "text")
        self.assertGreaterEqual(tree.winfo_width() - others, 250)  # 窓の中に実際に見えている幅

    def test_editor_asks_before_removing_and_keeps_the_voice_in_use(self):
        self.app.open_voice_editor()
        editor = self.app.voice_editor
        with mock.patch.object(appmod.messagebox, "askyesno", return_value=False) as ask:
            editor.tree.selection_set(LONG_A)
            editor.delete()
            ask.assert_not_called()
            self.assertEqual(editor.note.cget("text"), i18n.t("voices.in_use"))
            editor.tree.selection_set(LONG_B)
            editor.delete()
            self.assertEqual(ask.call_count, 1)
            self.assertIn(LONG_B, self.ids())
            ask.return_value = True
            editor.delete()
        self.assertEqual(self.ids().count(LONG_B), 0)
        self.assertIn(LONG_A, self.ids())


if __name__ == "__main__":
    unittest.main()
