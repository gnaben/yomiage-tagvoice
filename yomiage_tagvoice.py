"""GUI 本体。

起動: Windows は pythonw.exe yomiage_tagvoice.py [--minimized]、macOS は python3 yomiage_tagvoice.py [--minimized]
画面の文字列は i18n.py にあり、言語は画面の Language で切り替える（再起動は要らない）。
"""
import ctypes
import json
import os
import queue
import sys
import threading
import tkinter as tk
from tkinter import filedialog, messagebox, ttk

import engine as eng
import i18n
from i18n import t
from tooltip import Tooltip

# タグが揃っているときだけ出す、組み合わせのプリセット
PRESET_COMBOS = [["report", "question"], ["question", "alert"], ["report", "question", "alert"]]
# 生成モデルのプルダウンに出す候補（モデル名, 補足の i18n キー）。ここに無い名前も欄に直接書ける。
MODEL_PRESETS = [
    ("drama-3", "model_note.default"),
    ("s3-pro", None),
    ("s2.1-pro", None),
    ("s3-pro-free", "model_note.free"),
    ("s2.1-pro-free", "model_note.free"),
    # この PC の中の Irodori-TTS で作るもの（engine.irodori.MODELS）
    ("irodori", "model_note.irodori"),
    ("irodori-pdd4", "model_note.irodori_pdd4"),
    ("irodori-pdd2", "model_note.irodori_pdd2"),
    ("irodori-int8", "model_note.irodori_int8"),
    ("irodori-mf-int8", "model_note.irodori_mf_int8"),
]
# 「文章を作って再生」の囲むタグ。選んだ範囲を囲む（選んでいなければ空の対を入れて、間にカーソルを置く）。
# カーソルの位置に入れる演技タグは、言語ごとに i18n.ACTING_TAGS にある。
WRAP_TAGS = [("<soft>", "</soft>"), ("<slow>", "</slow>"), ("<whisper>", "</whisper>")]
FONT = "Hiragino Sans" if eng.IS_MAC else "Yu Gothic UI"
# 右クリックにあたる操作。macOS では、右ボタンは Button-2 で、Control を押しながらのクリックも同じ意味
RIGHT_CLICKS = ["<Button-2>", "<Control-Button-1>", "<Button-3>"] if eng.IS_MAC else ["<Button-3>"]
# 「生成して再生」のキー。macOS では Command+Return でも効く
SPEAK_KEYS = ["<Control-Return>"] + (["<Command-Return>"] if eng.IS_MAC else [])


def uses_irodori_cpu(engine):
    """Irodori を irodori-cpu で動かしているか（macOS）。"""
    return getattr(engine.irodori, "BACKEND", "") == "cpu"


def model_labels(engine):
    """モデルのプルダウンに出す文字列（今の言語で）。

    irodori-cpu で動かすとき（macOS）は、irodori 系の補足が、そちらの中身に合う。
    """
    cpu = uses_irodori_cpu(engine)

    def note_key(name, note):
        return note + ".cpu" if cpu and eng.irodori.is_irodori(name) else note

    return [
        t("model_note.format", name=name, note=t(note_key(name, note))) if note else name
        for name, note in MODEL_PRESETS
    ]


def short_voice(voice):
    """声の ID の短い表示。長いものは先頭だけ（例: 0123abcd…）。"""
    return f"{voice[:8]}…" if len(voice) > 12 else voice


def voice_column_labels(voices):
    """声のリストから、履歴の「声」の列に出す {ID: 表示} を作る。

    幅を取らないように、名前があれば名前だけ、無ければ短い ID。同じ名前の声が2つ以上あるときは、
    見分けがつくように、その声だけ名前の後ろに短い ID を付ける。
    """
    names = [v["name"] for v in voices]
    return {
        v["id"]: short_voice(v["id"]) if not v["name"]
        else v["name"] if names.count(v["name"]) == 1
        else f"{v['name']} ({short_voice(v['id'])})"
        for v in voices
    }


def voice_labels(voices):
    """声のリスト [{"name", "id"}] から、プルダウンに出す [(表示, ID)] を作る。

    名前があれば「名前 (ID の先頭…)」、無ければ ID をそのまま。表示は重ならないようにする。
    """
    out = {}
    for v in voices:
        voice, name = v["id"], v["name"]
        label = voice
        if name:
            label = f"{name} ({short_voice(voice)})"
            if label in out:
                label = f"{name} ({voice})"
        out[label] = voice
    return list(out.items())


def build_presets(labels):
    """今のタグ一覧 {キー: 表示名} から、フィルタのプリセット [(名前, ON にするキー)] を作る。"""
    keys = list(labels)
    presets = [(t("preset.all"), keys)]
    presets += [(t("preset.only", label=labels[k]), [k]) for k in keys]
    presets += [
        (t("preset.join").join(labels[k] for k in combo), combo)
        for combo in PRESET_COMBOS if all(k in labels for k in combo)
    ]
    if len(keys) > 2:
        presets += [(t("preset.except", label=labels[k]), [x for x in keys if x != k]) for k in keys]
    presets.append((t("preset.none"), []))
    return presets


def tip(owner, widget, name, /, **kw):
    """部品に、マウスを載せたときの説明（i18n の tip.…）を付ける。部品をそのまま返す。

    文言は出すときに引くので、言語を切り替えても合う。付けたものは owner.tips に入る。
    """
    owner.tips.append(Tooltip(widget, lambda: t(name, **kw)))
    return widget


def already_running():
    """二重起動を見つける。つかんだもの（ハンドルやファイル）は終了まで持ち続ける。

    Windows は名前つきミューテックス、ほかの OS はアプリのフォルダに置くロックファイル。
    """
    if eng.IS_WINDOWS:
        k32 = ctypes.WinDLL("kernel32", use_last_error=True)
        already_running.handle = k32.CreateMutexW(None, False, eng.MUTEX_NAME)
        return ctypes.get_last_error() == 183  # ERROR_ALREADY_EXISTS
    import fcntl  # Windows には無いので、ここで読み込む
    already_running.handle = open(os.path.join(eng.BASE, ".app.lock"), "w")
    try:
        fcntl.flock(already_running.handle, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except OSError:
        return True
    return False


class VoiceField:
    """声を選ぶ欄。リストから選ぶことも、ID を直接書くこともできる（モデルの欄と同じ操作）。

    欄には名前つきの表示が入るので、ID は voice_id() で読み、set_voice() で入れる。
    empty を渡すと、「声を指定しない」を表す選択肢として、その文字列を一覧の先頭に出す。
    """

    def __init__(self, parent, engine, width, empty=""):
        self.engine = engine
        self.empty = empty
        self.var = tk.StringVar()
        self.combo = ttk.Combobox(parent, textvariable=self.var, width=width)
        self.labels = []
        self.reload()

    def reload(self):
        """声のリストが変わったら、一覧と表示を作り直す。選んでいた声と、書きかけの文字は保つ。"""
        current = self.voice_id()  # 変わる前の一覧で読む
        self.labels = voice_labels(self.engine.voice_list())
        self.combo.config(values=([self.empty] if self.empty else []) + [label for label, _ in self.labels])
        if current is not None:
            self.set_voice(current)

    def voice_id(self):
        """欄が指す声の ID。空なら ""。ID として読めない文字列なら None。"""
        text = self.var.get().strip()
        if not text or text == self.empty:
            return ""
        for label, voice in self.labels:
            if text in (label, voice):
                return voice
        named = [v["id"] for v in self.engine.voice_list() if v["name"] == text]
        if len(named) == 1:  # 名前だけを書いたとき
            return named[0]
        # 表示を途中まで消したものなどを、ID として送らないようにする
        if any(c.isspace() or c == "…" for c in text):
            return None
        return eng.optional_name(text)  # 長すぎるものは None

    def set_voice(self, voice):
        text = next((label for label, v in self.labels if v == voice), voice) or self.empty
        if text != self.var.get():  # 同じなら触らない（カーソルの位置と、横の一言を保つ）
            self.var.set(text)

    def typed(self):
        """言語の切り替えで作り直すときに、set_voice() に渡して持ち越す値。"""
        voice = self.voice_id()
        return self.var.get() if voice is None else voice


class App:
    def __init__(self, root, engine, ws=None, shared=None):
        self.root = root
        self.engine = engine
        self.ws = ws
        self.shared = shared  # 共有フォルダの見張り（無ければ、その欄は設定だけできる）
        self.ws_info = None  # 最後に届いたサーバーの状態 (port, clients, error)
        self.state_info = ("idle", 0)
        self.note = ("", {})  # 履歴の上に出す一言（i18n のキーと穴埋め）
        self.tag_editor = None
        self.voice_editor = None
        self.composer = None
        self.entry_editor = None
        self._vol_job = None
        root.title(eng.APP_TITLE)
        root.geometry("1230x890")
        root.minsize(520, 400)
        self.build()
        root.protocol("WM_DELETE_WINDOW", self.on_close)
        self._poll_job = root.after(200, self.poll)

    # ---- 画面を作る（言語を切り替えたときは、全部壊して作り直す） ----
    def build(self):
        root, engine, s = self.root, self.engine, self.engine.settings
        self.language = s["language"]
        self.tips = []  # この画面に付けた説明（ツールチップ）

        top = ttk.Frame(root, padding=8)
        top.pack(fill="x")
        self.status = tk.StringVar()
        tip(self, ttk.Label(top, textvariable=self.status, font=(FONT, 12, "bold")),
            "tip.status").pack(side="left")
        self.lang_combo = ttk.Combobox(
            top, state="readonly", width=9, values=list(i18n.LANGUAGES.values())
        )
        self.lang_combo.set(i18n.LANGUAGES[self.language])
        self.lang_combo.pack(side="right")
        self.lang_combo.bind("<<ComboboxSelected>>", self.on_language)
        tip(self, self.lang_combo, "tip.language")
        ttk.Label(top, text=t("language")).pack(side="right", padx=(12, 4))
        self.enabled = tk.BooleanVar(value=s["enabled"])
        tip(self, ttk.Checkbutton(
            top, text=t("speech_on"), variable=self.enabled,
            command=lambda: engine.update_settings(enabled=self.enabled.get()),
        ), "tip.speech_on").pack(side="right")
        self.keep = tk.BooleanVar(value=s["keep_when_off"])
        tip(self, ttk.Checkbutton(
            top, text=t("keep_when_off"), variable=self.keep,
            command=lambda: engine.update_settings(keep_when_off=self.keep.get()),
        ), "tip.keep_when_off").pack(side="right", padx=8)

        filt = ttk.LabelFrame(root, text=t("filter.title"), padding=8)
        filt.pack(fill="x", padx=8)
        self.preset = tk.StringVar()
        self.preset_combo = ttk.Combobox(filt, textvariable=self.preset, state="readonly", width=24)
        self.preset_combo.pack(side="left", anchor="n")
        self.preset_combo.bind("<<ComboboxSelected>>", self.on_preset)
        tip(self, self.preset_combo, "tip.preset")
        self.boxes = ttk.Frame(filt)  # タグが多いときは、5つずつ折り返して並べる
        self.boxes.pack(side="left", padx=(10, 0))
        tip(self, ttk.Button(filt, text=t("edit_tags"), command=self.open_tag_editor),
            "tip.edit_tags").pack(side="right", anchor="n")
        self.build_filter()

        voice = ttk.LabelFrame(root, text=t("voice.title"), padding=8)
        voice.pack(fill="x", padx=8, pady=(8, 0))
        ttk.Label(voice, text=t("model")).pack(side="left")
        self.model = tk.StringVar(value=s["tts_model"])
        self.model_combo = ttk.Combobox(voice, textvariable=self.model, width=16, values=model_labels(self.engine))
        self.model_combo.pack(side="left", padx=(4, 10))
        self.model_combo.bind("<<ComboboxSelected>>", self.on_model_selected)
        tip(self, self.model_combo, "tip.model")
        ttk.Label(voice, text=t("voice_id")).pack(side="left")
        self.voice_field = VoiceField(voice, engine, width=36)
        self.voice_field.set_voice(s["tts_reference_id"])
        self.voice = self.voice_field.var
        self.voice_field.combo.pack(side="left", padx=4)
        self.voice_field.combo.bind("<<ComboboxSelected>>", self.on_voice_selected)
        tip(self, self.voice_field.combo, "tip.voice_id")
        tip(self, ttk.Button(voice, text=t("apply"), command=self.on_voice_apply),
            "tip.apply").pack(side="left", padx=4)
        tip(self, ttk.Button(voice, text=t("reset_default"), command=self.on_voice_default),
            "tip.reset_default").pack(side="left")
        tip(self, ttk.Button(voice, text=t("voices.open"), command=self.open_voice_editor),
            "tip.voices.open").pack(side="left", padx=4)
        self.voice_note = ttk.Label(voice, text="")
        self.voice_note.pack(side="left", padx=8)
        for e in (self.model_combo, self.voice_field.combo):
            e.bind("<Return>", lambda _e: self.on_voice_apply())
        for var in (self.model, self.voice):
            var.trace_add("write", lambda *_: self.sync_voice_note())

        local = ttk.LabelFrame(root, text=t("irodori.title"), padding=8)
        local.pack(fill="x", padx=8, pady=(8, 0))
        row = ttk.Frame(local)
        row.pack(fill="x")
        ttk.Label(row, text=t("irodori.state")).pack(side="left")
        self.irodori_status = tk.StringVar()
        # macOS では irodori-cpu を使うので、場所の欄と説明がそれ用になる
        cpu = self.irodori_cpu = uses_irodori_cpu(self.engine)
        suffix = ".cpu" if cpu else ""
        tip(self, ttk.Label(row, textvariable=self.irodori_status, font=(FONT, 9, "bold")),
            "tip.irodori.status.cpu" if cpu else "tip.irodori.status").pack(side="left", padx=(4, 16))
        ttk.Label(row, text=t("irodori.keep")).pack(side="left")
        self.irodori_keep = ttk.Combobox(row, state="readonly", width=12)
        self.irodori_keep.pack(side="left", padx=(4, 10))
        self.irodori_keep.bind("<<ComboboxSelected>>", self.on_irodori_keep)
        tip(self, self.irodori_keep, "tip.irodori.keep.cpu" if cpu else "tip.irodori.keep")
        tip(self, ttk.Button(row, text=t("irodori.release"), command=self.on_irodori_release),
            "tip.irodori.release.cpu" if cpu else "tip.irodori.release").pack(side="left")
        self.irodori_error = ttk.Label(row, text="", foreground="#b00020")
        self.irodori_error.pack(side="left", padx=8)
        row = ttk.Frame(local)
        row.pack(fill="x", pady=(6, 0))
        ttk.Label(row, text=t("irodori.dir" + suffix)).pack(side="left")
        self.irodori_dir = tk.StringVar()
        tip(self, ttk.Entry(row, textvariable=self.irodori_dir, state="readonly"),
            "tip.irodori.dir.cpu" if cpu else "tip.irodori.dir").pack(side="left", fill="x", expand=True, padx=4)
        tip(self, ttk.Button(row, text=t("irodori.choose"), command=self.on_irodori_dir),
            "tip.irodori.dir.cpu" if cpu else "tip.irodori.dir").pack(side="left")
        ttk.Label(row, text=t("irodori.ref" + suffix)).pack(side="left", padx=(12, 0))
        self.irodori_ref = tk.StringVar()
        tip(self, ttk.Entry(row, textvariable=self.irodori_ref, state="readonly"),
            "tip.irodori.ref.cpu" if cpu else "tip.irodori.ref").pack(side="left", fill="x", expand=True, padx=4)
        tip(self, ttk.Button(row, text=t("irodori.choose"), command=self.on_irodori_ref),
            "tip.irodori.ref.cpu" if cpu else "tip.irodori.ref").pack(side="left")

        shared = ttk.LabelFrame(root, text=t("shared.title"), padding=8)
        shared.pack(fill="x", padx=8, pady=(8, 0))
        row = ttk.Frame(shared)
        row.pack(fill="x")
        self.shared_on = tk.BooleanVar(value=s["shared_enabled"])
        tip(self, ttk.Checkbutton(
            row, text=t("shared.enable"), variable=self.shared_on, command=self.on_shared_toggle
        ), "tip.shared.enable").pack(side="left")
        tip(self, ttk.Button(row, text=t("shared.choose"), command=self.on_shared_choose),
            "tip.shared.choose").pack(side="left", padx=(10, 4))
        # 右側から先に置く（窓を縮めても、間隔の欄が隠れないように）
        ttk.Label(row, text=t("shared.seconds")).pack(side="right")
        self.shared_interval = tk.StringVar(value=str(s["shared_interval"]))
        spin = ttk.Spinbox(
            row, from_=eng.SHARED_INTERVAL_MIN, to=eng.SHARED_INTERVAL_MAX, width=4,
            textvariable=self.shared_interval, command=self.on_shared_interval,
        )
        spin.pack(side="right", padx=4)
        tip(self, spin, "tip.shared.interval")
        for sequence in ("<Return>", "<FocusOut>"):  # 手で打った数字は、Enter か欄を出たときに効く
            spin.bind(sequence, lambda _e: self.on_shared_interval())
        tip(self, ttk.Label(row, text=t("shared.interval")),
            "tip.shared.interval").pack(side="right", padx=(10, 0))
        self.shared_dir = tk.StringVar()
        tip(self, ttk.Entry(row, textvariable=self.shared_dir, state="readonly"),
            "tip.shared.dir").pack(side="left", fill="x", expand=True)
        row = ttk.Frame(shared)
        row.pack(fill="x", pady=(6, 0))
        self.shared_cleanup = tk.BooleanVar(value=s["shared_cleanup"])
        tip(self, ttk.Checkbutton(
            row, text=t("shared.cleanup"), variable=self.shared_cleanup,
            command=lambda: engine.update_settings(shared_cleanup=self.shared_cleanup.get()),
        ), "tip.shared.cleanup").pack(side="left")
        self.shared_status = tk.StringVar()
        tip(self, ttk.Label(row, textvariable=self.shared_status, font=(FONT, 9, "bold")),
            "tip.shared.status").pack(side="left", padx=(16, 0))
        tip(self, ttk.Label(row, text=t("shared.warning"), foreground="#b00020"),
            "tip.shared.warning").pack(side="right")
        row = ttk.Frame(shared)
        row.pack(fill="x", pady=(6, 0))
        self.shared_commands = tk.BooleanVar(value=s["shared_commands"])
        tip(self, ttk.Checkbutton(
            row, text=t("shared.commands"), variable=self.shared_commands,
            command=lambda: engine.update_settings(shared_commands=self.shared_commands.get()),
        ), "tip.shared.commands").pack(side="left")

        ctl = ttk.Frame(root, padding=8)
        ctl.pack(fill="x")
        ttk.Label(ctl, text=t("volume")).pack(side="left")
        self.volume = tk.IntVar(value=s["volume"])
        self.vol_label = ttk.Label(ctl, text=str(s["volume"]), width=4)
        tip(self, ttk.Scale(
            ctl, from_=0, to=100, variable=self.volume, command=self.on_volume, length=180
        ), "tip.volume").pack(side="left", padx=4)
        self.vol_label.pack(side="left")
        tip(self, ttk.Button(ctl, text=t("clear_queue"), command=engine.clear_queue),
            "tip.clear_queue").pack(side="right")
        tip(self, ttk.Button(ctl, text=t("stop"), command=engine.stop_playback),
            "tip.stop").pack(side="right", padx=4)
        tip(self, ttk.Button(ctl, text=t("replay_selected"), command=self.on_replay),
            "tip.replay_selected").pack(side="right")
        tip(self, ttk.Button(ctl, text=t("compose_open"), command=self.open_composer),
            "tip.compose_open").pack(side="right", padx=4)

        regen = ttk.Frame(root, padding=(8, 0, 8, 8))
        regen.pack(fill="x")
        ttk.Label(regen, text=t("regen.label")).pack(side="left")
        ttk.Label(regen, text=t("model")).pack(side="left", padx=(8, 0))
        self.regen_model = tk.StringVar(value=s["tts_model"])
        self.regen_combo = ttk.Combobox(
            regen, textvariable=self.regen_model, width=16, values=model_labels(self.engine)
        )
        self.regen_combo.pack(side="left", padx=6)
        self.regen_combo.bind("<<ComboboxSelected>>", self.on_regen_model_selected)
        self.regen_combo.bind("<Return>", lambda _e: self.on_regen())
        tip(self, self.regen_combo, "tip.regen_model")
        ttk.Label(regen, text=t("regen.voice")).pack(side="left")
        self.regen_voice = VoiceField(regen, engine, width=36, empty=t("regen.same_voice"))
        self.regen_voice.combo.pack(side="left", padx=6)
        self.regen_voice.combo.bind(
            "<<ComboboxSelected>>", lambda _e: self.regen_voice.combo.selection_clear())
        self.regen_voice.combo.bind("<Return>", lambda _e: self.on_regen())
        tip(self, self.regen_voice.combo, "tip.regen_voice")
        tip(self, ttk.Button(regen, text=t("regen.button"), command=self.on_regen),
            "tip.regen_button").pack(side="left")
        self.regen_note = ttk.Label(regen, text="")
        self.regen_note.pack(side="left", padx=8)

        hist = ttk.Frame(root, padding=(8, 0, 8, 8))
        hist.pack(fill="both", expand=True)
        cols = ("time", "category", "source", "ip", "model", "voice", "gen_time", "status", "text")
        self.tree = ttk.Treeview(hist, columns=cols, show="headings", selectmode="browse")
        for col, width in (("time", 130), ("category", 90), ("source", 84), ("ip", 100),
                           ("model", 150), ("voice", 110), ("gen_time", 120), ("status", 150),
                           ("text", 300)):
            self.tree.heading(col, text=t("col." + col))
            if col == "gen_time":
                width = self.gen_time_width(width)
            self.tree.column(col, width=width, stretch=(col == "text"))
        sb = ttk.Scrollbar(hist, command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        # 選んだ行の本文を、タグも改行もそのまま全文で見せる欄。見出し・送信者・meta と、編集前の本文もここに出す
        detail_box = ttk.Frame(hist)
        detail_box.pack(side="bottom", fill="x", pady=(6, 0))
        self.edit_button = ttk.Button(detail_box, text=t("edit.open"), command=self.open_entry_editor,
                                      state="disabled")
        self.edit_button.pack(side="right", anchor="n", padx=(6, 0))
        tip(self, self.edit_button, "tip.edit.open")
        detail_sb = ttk.Scrollbar(detail_box)
        detail_sb.pack(side="right", fill="y")
        self.detail = tk.Text(detail_box, height=6, wrap="char", state="disabled",
                              font=(FONT, 10), relief="solid", borderwidth=1,
                              yscrollcommand=detail_sb.set)
        self.detail.pack(side="left", fill="x", expand=True)
        detail_sb.config(command=self.detail.yview)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.show_detail())
        sb.pack(side="right", fill="y")
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<Double-1>", lambda e: self.on_replay())
        self.tips.append(Tooltip(self.tree, self.tree_tip))
        tip(self, self.detail, "tip.detail")
        self.menu = tk.Menu(root, tearoff=False)
        self.fill_menu()
        for sequence in RIGHT_CLICKS:
            self.tree.bind(sequence, self.on_right_click)

        bottom = ttk.Frame(root, padding=(8, 0, 8, 8))
        bottom.pack(fill="x", side="bottom", before=hist)
        self.ws_status = tk.StringVar()
        tip(self, ttk.Label(bottom, textvariable=self.ws_status), "tip.ws_status").pack(side="left")
        if self.ws is not None:
            tip(self, ttk.Button(bottom, text=t("copy_token"), command=self.copy_token),
                "tip.copy_token").pack(side="right")

        self.show_state()
        self.show_ws()
        self.show_shared()
        self.show_irodori()
        self.show_note()
        self.refresh_history()

    def rebuild(self):
        """言語が変わったとき: 画面を全部壊して、今の言語で作り直す。開いていた小窓も開き直す。"""
        selected = self.tree.selection()
        draft = self.composer.snapshot() if self.window_open(self.composer) else None
        editing_tags = self.window_open(self.tag_editor)
        editing_voices = self.window_open(self.voice_editor)
        editing_entry = self.entry_editor.snapshot() if self.window_open(self.entry_editor) else None
        # 書きかけの欄も持ち越す
        typed = (self.model.get(), self.voice_field.typed(), self.regen_model.get(), self.regen_voice.typed())
        for w in self.root.winfo_children():  # 小窓とメニューも子なので、一緒に消える
            w.destroy()
        self.tag_editor = self.voice_editor = self.composer = self.entry_editor = None
        self.build()
        self.model.set(typed[0])
        self.voice_field.set_voice(typed[1])
        self.regen_model.set(typed[2])
        self.regen_voice.set_voice(typed[3])
        if selected and self.tree.exists(selected[0]):
            self.tree.selection_set(selected[0])
        if draft is not None:
            self.open_composer()
            self.composer.restore(draft)
        if editing_tags:
            self.open_tag_editor()
        if editing_voices:
            self.open_voice_editor()
        if editing_entry is not None:
            self.open_entry_editor(editing_entry["id"])
            if self.window_open(self.entry_editor):
                self.entry_editor.restore(editing_entry)

    def tree_tip(self):
        """履歴の、マウスの下にある場所の説明。見出しなら列の意味、行なら使える操作。"""
        x = self.tree.winfo_pointerx() - self.tree.winfo_rootx()
        y = self.tree.winfo_pointery() - self.tree.winfo_rooty()
        return self.tree_tip_at(x, y)

    def tree_tip_at(self, x, y):
        region = self.tree.identify_region(x, y)
        if region == "heading":
            return t("tip.col." + self.tree.column(self.tree.identify_column(x), "id"))
        if region == "cell" and self.tree.identify_row(y):
            return t("tip.row")
        return ""

    @staticmethod
    def window_open(sub):
        return sub is not None and sub.win.winfo_exists()

    def on_language(self, _event=None):
        lang = list(i18n.LANGUAGES)[self.lang_combo.current()]
        if lang != self.engine.settings["language"]:
            self.engine.update_settings(language=lang)
            self.rebuild()

    # ---- 表示の更新 ----
    def show_state(self):
        state, pending = self.state_info
        self.status.set(t("status.line", state=t("state." + state), n=pending))

    def show_ws(self):
        if self.ws is None:
            self.ws_status.set(t("ws.disabled"))
        elif self.ws_info is None:
            self.ws_status.set(t("ws.starting"))
        elif self.ws_info[2]:
            self.ws_status.set(t("ws.failed", error=self.ws_info[2]))
        else:
            self.ws_status.set(t("ws.listening", port=self.ws_info[0], n=self.ws_info[1]))

    def show_shared(self):
        """共有フォルダの欄の、フォルダの場所と状態。"""
        s = self.engine.settings
        self.shared_dir.set(s["shared_dir"] or t("shared.no_folder"))
        if self.shared is not None and self.shared.status:
            status = self.shared.status
        else:  # 見張りがまだ1回も動いていないとき
            status = "off" if not s["shared_enabled"] else "unset" if not s["shared_dir"] else "watching"
        self.shared_status.set(t("shared.status." + status))

    def set_note(self, key="", **kw):
        self.note = (key, kw)
        self.show_note()

    def show_note(self):
        key, kw = self.note
        self.regen_note.config(text=t(key, **kw) if key else "")

    # ---- フィルタ ----
    def build_filter(self):
        """今のタグ一覧に合わせて、チェックボックスとプリセットを作り直す。"""
        s = self.engine.settings
        labels = self.engine.category_labels()
        for w in self.boxes.winfo_children():
            w.destroy()
        self.presets = build_presets(labels)
        self.preset_combo.config(values=[p[0] for p in self.presets] + [t("preset.custom")])
        self.cats = {}
        for i, (c, label) in enumerate(labels.items()):
            v = tk.BooleanVar(value=s["categories"][c])
            self.cats[c] = v
            tip(self, ttk.Checkbutton(
                self.boxes, text=label, variable=v, command=self.on_cat
            ), "tip.cat", key=c).grid(row=i // 5, column=i % 5, sticky="w", padx=(0, 12))
        self.sync_preset()

    def open_composer(self):
        if self.window_open(self.composer):
            self.composer.win.lift()
            return
        self.composer = Composer(self.root, self.engine)

    def open_tag_editor(self):
        if self.window_open(self.tag_editor):
            self.tag_editor.win.lift()
            return
        self.tag_editor = TagEditor(self.root, self.engine)

    def open_voice_editor(self):
        if self.window_open(self.voice_editor):
            self.voice_editor.win.lift()
            return
        self.voice_editor = VoiceEditor(self.root, self.engine)

    def open_entry_editor(self, entry_id=None):
        """履歴の1件（指定が無ければ、選んでいる行）の編集の小窓を開く。コマンドの行は開かない。"""
        with self.engine.lock:
            entry = next((h for h in self.engine.history if h["id"] == entry_id), None)
        if entry_id is None:
            entry = self.selected_entry()
        if entry is None:
            self.set_note("note.select_row")
            return
        if entry.get("kind") == "command":
            self.set_note("note.edit_command")
            return
        if self.window_open(self.entry_editor):  # 一度に開くのは1つ
            self.entry_editor.win.destroy()
        self.set_note()
        self.entry_editor = EntryEditor(self.root, self.engine, entry, self.set_note)

    def on_preset(self, _event=None):
        chosen = dict(self.presets).get(self.preset.get())
        if chosen is None:
            return
        for c, v in self.cats.items():
            v.set(c in chosen)
        self.save_cats()

    def on_cat(self):
        self.sync_preset()
        self.save_cats()

    def sync_preset(self):
        on = {c for c, v in self.cats.items() if v.get()}
        name = next((n for n, cs in self.presets if set(cs) == on), t("preset.custom"))
        self.preset.set(name)

    def save_cats(self):
        self.engine.update_settings(categories={c: v.get() for c, v in self.cats.items()})

    # ---- 共有フォルダ ----
    def on_shared_toggle(self):
        if self.shared_on.get() and not self.engine.settings["shared_dir"]:
            self.on_shared_choose()  # フォルダが決まっていなければ、先に選んでもらう
            if not self.engine.settings["shared_dir"]:
                self.shared_on.set(False)
                return
        self.engine.update_settings(shared_enabled=self.shared_on.get())
        self.show_shared()

    def on_shared_choose(self):
        current = self.engine.settings["shared_dir"]
        folder = filedialog.askdirectory(
            parent=self.root, title=t("shared.choose_title"), mustexist=True,
            initialdir=current if os.path.isdir(current) else None,
        )
        if folder:
            self.engine.update_settings(shared_dir=os.path.normpath(folder))
            self.show_shared()

    def on_shared_interval(self):
        """間隔（秒）。範囲の外や数字でないものは、範囲に収めるか今の値に戻す。保存してすぐ効く。"""
        try:
            value = int(float(self.shared_interval.get()))
        except ValueError:
            value = self.engine.settings["shared_interval"]
        value = max(eng.SHARED_INTERVAL_MIN, min(eng.SHARED_INTERVAL_MAX, value))
        self.shared_interval.set(str(value))
        if value != self.engine.settings["shared_interval"]:
            self.engine.update_settings(shared_interval=value)

    # ---- Irodori-TTS ----
    @staticmethod
    def keep_label(minutes):
        if minutes == eng.irodori.KEEP_NEVER:
            return t("irodori.keep.never")
        if minutes == eng.irodori.KEEP_FOREVER:
            return t("irodori.keep.forever")
        return t("irodori.keep.min", n=f"{minutes:g}")

    def show_irodori(self):
        """Irodori-TTS の欄の、常駐の状態・常駐時間・場所。"""
        manager, s = self.engine.irodori, self.engine.settings
        state, model = manager.status()
        # 載っていないときは、使えるかどうか（場所が未設定・見つからない）を先に知らせる
        problem = manager.problem() if state == "unloaded" else None
        status = t("irodori.status." + (problem or state), model=model or "")
        # 常駐中で、大きさが測れているときだけ、後ろに足す（測れなければ何も足さない）
        size = getattr(manager, "resident_size", lambda: None)() if state == "resident" else None
        if size:
            status += t("irodori.size." + size["kind"], gib=eng.irodori.gib(size["bytes"]))
        self.irodori_status.set(status)
        error = manager.last_error
        self.irodori_error.config(text=t("irodori.error", error=error[:90]) if error else "")
        keep = manager.keep_minutes()
        # settings.json に一覧に無い値（例: 1分）が書かれていたら、それも選択肢に出す
        self.keep_values = sorted(set(eng.irodori.KEEP_CHOICES) | {keep},
                                  key=lambda m: (m == eng.irodori.KEEP_FOREVER, m))
        self.irodori_keep.config(values=[self.keep_label(m) for m in self.keep_values])
        self.irodori_keep.set(self.keep_label(keep))
        if self.irodori_cpu:
            # 場所を選んでいなければ、自動で見つけたものを出す
            found = manager.binary()
            self.irodori_dir.set(s["irodori_cpu_bin"] or (
                t("irodori.auto_bin", path=found) if found else t("irodori.no_dir")))
        else:
            self.irodori_dir.set(s["irodori_dir"] or t("irodori.no_dir"))
        self.irodori_ref.set(s["irodori_ref_wav"] or t("irodori.no_ref"))

    def on_irodori_keep(self, _event=None):
        i = self.irodori_keep.current()
        self.irodori_keep.selection_clear()
        if i >= 0:
            self.engine.update_settings(irodori_keep_min=self.keep_values[i])

    def on_irodori_release(self):
        # プロセスが終わるのを待つので、画面を止めないように別スレッドで。結果は poll() で表示に出る
        threading.Thread(target=self.engine.irodori.release, daemon=True).start()

    def on_irodori_dir(self):
        if self.irodori_cpu:  # macOS: irodori-cpu の実行ファイルを選ぶ
            current = os.path.dirname(self.engine.settings["irodori_cpu_bin"] or self.engine.irodori.binary() or "")
            path = filedialog.askopenfilename(
                parent=self.root, title=t("irodori.choose_bin_title"),
                initialdir=current if os.path.isdir(current) else None,
            )
            if path:
                self.engine.update_settings(irodori_cpu_bin=os.path.normpath(path))
                self.show_irodori()
            return
        current = self.engine.settings["irodori_dir"]
        folder = filedialog.askdirectory(
            parent=self.root, title=t("irodori.choose_dir_title"), mustexist=True,
            initialdir=current if os.path.isdir(current) else None,
        )
        if folder:
            self.engine.update_settings(irodori_dir=os.path.normpath(folder))
            self.show_irodori()

    def on_irodori_ref(self):
        current = os.path.dirname(self.engine.settings["irodori_ref_wav"])
        path = filedialog.askopenfilename(
            parent=self.root, title=t("irodori.choose_ref_title"),
            filetypes=[(t("irodori.voice_files"), "*.gguf *.wav"), ("*", "*.*")] if self.irodori_cpu else
            [(t("irodori.audio_files"), "*.wav *.flac *.mp3 *.ogg *.opus *.m4a"), ("*", "*.*")],
            initialdir=current if os.path.isdir(current) else None,
        )
        if path:
            self.engine.update_settings(irodori_ref_wav=os.path.normpath(path))
            self.show_irodori()

    # ---- 音声（モデルと声） ----
    def on_voice_apply(self):
        model, voice = self.model.get().strip(), self.voice_field.voice_id()
        if not model:  # モデル名が空では Fish を呼べないので、今の設定に戻す
            self.model.set(self.engine.settings["tts_model"])
            self.voice_note.config(text=t("note.model_empty"))
            return
        if voice is None:
            self.voice_note.config(text=t("note.voice_bad"))
            return
        self.model.set(model)
        self.engine.update_settings(tts_model=model, tts_reference_id=voice)
        self.voice_field.reload()  # 初めての ID なら、リストに増えている
        self.voice_field.set_voice(voice)
        unavailable = eng.irodori.is_irodori(model) and (
            self.engine.irodori.problem() or not eng.irodori.model_key(model))
        self.voice_note.config(text=t("note.irodori_unavailable" if unavailable else "note.applied"))

    def on_model_selected(self, _event=None):
        """プルダウンから選んだら、補足を外したモデル名だけを欄に入れて、すぐ適用する。"""
        i = self.model_combo.current()
        if i >= 0:
            self.model.set(MODEL_PRESETS[i][0])
            self.model_combo.selection_clear()
            self.on_voice_apply()

    def on_voice_selected(self, _event=None):
        """プルダウンから声を選んだら、モデルと同じように、すぐ適用する。"""
        self.voice_field.combo.selection_clear()
        self.on_voice_apply()

    def reload_voices(self):
        """声のリストが変わったとき（新しい声が届いた・名前を付けた・消した）、プルダウンと履歴に反映する。"""
        self.voice_field.reload()
        self.regen_voice.reload()
        self.refresh_voice_column()
        if self.window_open(self.voice_editor):
            self.voice_editor.reload()

    def on_voice_default(self):
        self.model.set(eng.TTS_MODEL)
        self.voice_field.set_voice(eng.DEFAULT_VOICE)
        self.on_voice_apply()

    def sync_voice_note(self):
        s = self.engine.settings
        same = (self.model.get().strip(), self.voice_field.voice_id()) == (
            s["tts_model"], s["tts_reference_id"])
        self.voice_note.config(text="" if same else t("note.unapplied"))

    def load_settings_into_widgets(self):
        """設定が外から書き換えられたとき・タグを編集したとき、画面を今の設定に合わせる。"""
        s = self.engine.settings
        if s["language"] != self.language:  # settings.json で言語を書き換えたとき
            self.rebuild()
            return
        self.enabled.set(s["enabled"])
        self.keep.set(s["keep_when_off"])
        self.build_filter()  # タグの一覧そのものが変わっていることもある
        self.refresh_history()
        if self.window_open(self.tag_editor):
            self.tag_editor.reload()
        if self.window_open(self.composer):
            self.composer.reload_categories()
        self.volume.set(s["volume"])
        self.vol_label.config(text=str(s["volume"]))
        self.model.set(s["tts_model"])
        self.reload_voices()
        self.voice_field.set_voice(s["tts_reference_id"])
        self.voice_note.config(text="")
        self.shared_on.set(s["shared_enabled"])
        self.shared_interval.set(str(s["shared_interval"]))
        self.shared_cleanup.set(s["shared_cleanup"])
        self.shared_commands.set(s["shared_commands"])
        self.show_shared()
        self.show_irodori()

    def show_command_result(self):
        """コマンド（commands.py）が設定を変えたとき、変わりうる部品だけを今の設定に合わせる。

        発話 ON/OFF・タグのチェック・音量だけ。書きかけのモデルや声の欄には触らない。
        """
        s = self.engine.settings
        self.enabled.set(s["enabled"])
        for c, v in self.cats.items():
            if c in s["categories"]:
                v.set(s["categories"][c])
        self.sync_preset()
        if self._vol_job:  # 手でつまみを動かした直後の保存が、コマンドの値を上書きしないように
            self.root.after_cancel(self._vol_job)
            self._vol_job = None
        self.volume.set(s["volume"])
        self.vol_label.config(text=str(s["volume"]))

    # ---- 音量 ----
    def on_volume(self, _value):
        v = int(float(self.volume.get()))
        self.vol_label.config(text=str(v))
        self.engine.settings["volume"] = v  # 再生中の音にもすぐ効く
        if self._vol_job:
            self.root.after_cancel(self._vol_job)
        self._vol_job = self.root.after(500, lambda: self.engine.update_settings(volume=v))

    # ---- 履歴 ----
    def on_regen_model_selected(self, _event=None):
        i = self.regen_combo.current()
        if i >= 0:  # 補足を外したモデル名だけを欄に入れる
            self.regen_model.set(MODEL_PRESETS[i][0])
            self.regen_combo.selection_clear()

    def on_regen(self):
        sel = self.tree.selection()
        model, voice = self.regen_model.get().strip(), self.regen_voice.voice_id()
        if not sel:
            self.set_note("note.select_row")
        elif not model:
            self.set_note("note.model_required")
        elif voice is None:
            self.set_note("note.voice_bad")
        else:
            self.set_note()
            self.engine.replay_with_model(sel[0], model, voice or None)  # 空なら元の声のまま

    def on_right_click(self, event):
        row = self.tree.identify_row(event.y)
        if not row:
            return
        self.tree.selection_set(row)  # 右クリックした行を選んでからメニューを出す
        self.fill_menu(self.selected_entry())
        has_audio = self.engine.audio_path(row) is not None
        self.menu.entryconfigure(self.export_index, state="normal" if has_audio else "disabled")
        self.menu.tk_popup(event.x_root, event.y_root)

    def fill_menu(self, entry=None):
        """右クリックのメニューを、その行に合わせて作り直す。コマンドの行には、読み上げと編集を出さない。"""
        speech = not (entry and entry.get("kind") == "command")
        self.menu.delete(0, "end")
        self.menu.add_command(label=t("menu.replay"), command=self.on_replay)
        if speech:
            self.menu.add_command(label=t("menu.speak_now"), command=self.on_speak_now)
        self.menu.add_command(label=t("menu.regen"), command=self.on_regen)
        self.menu.add_separator()
        if speech:
            self.menu.add_command(label=t("menu.edit"), command=self.open_entry_editor)
        self.menu.add_command(label=t("menu.copy"), command=self.on_copy_text)
        self.menu.add_command(label=t("menu.export"), command=self.on_export)
        self.export_index = self.menu.index("end")

    def on_speak_now(self):
        """選んだ行を、今すぐ1回読み上げる。フィルタで落ちた行・OFF 中に破棄した行にも使える。

        発話 OFF やタグのフィルタには関係なく鳴り、その設定は変えない（engine.replay と同じ処理）。
        """
        entry = self.selected_entry()
        if entry is None:
            self.set_note("note.select_row")
        elif entry.get("kind") == "command":
            self.set_note("note.speak_command")
        else:
            self.set_note()
            self.engine.speak_now(entry["id"])

    def selected_entry(self):
        sel = self.tree.selection()
        with self.engine.lock:
            return next((h for h in self.engine.history if sel and h["id"] == sel[0]), None)

    def show_detail(self):
        entry = self.selected_entry()
        self.detail.config(state="normal")
        self.detail.delete("1.0", "end")
        if entry:
            self.detail.insert("1.0", self.detail_text(entry))
        self.detail.config(state="disabled")
        editable = bool(entry) and entry.get("kind") != "command"
        self.edit_button.config(state="normal" if editable else "disabled")

    def detail_text(self, entry):
        """詳細の欄に出す文字列。見出し・送信者・編集の印、本文、編集前の本文、meta の順。"""
        head = []
        if entry.get("title"):
            head.append(t("detail.title", title=entry["title"]))
        if entry.get("from"):
            head.append(t("detail.from", sender=entry["from"]))
        if entry.get("edited"):
            head.append(t("detail.edited", time=entry.get("edited_at") or t("dash")))
        parts = head + [entry["text"]]
        if entry.get("edited") and isinstance(entry.get("original_text"), str):
            tag = self.engine.category_label(entry.get("original_category") or entry["category"])
            parts += ["", t("detail.original", tag=tag), entry["original_text"]]
        if isinstance(entry.get("meta"), dict):
            parts += ["", t("detail.meta"), json.dumps(entry["meta"], ensure_ascii=False, indent=2)]
        return "\n".join(parts)

    def on_copy_text(self):
        """選んだ履歴の原文（演技タグも改行も含む全文）をコピーする。"""
        entry = self.selected_entry()
        if entry:
            self.root.clipboard_clear()
            self.root.clipboard_append(entry["text"])
            self.set_note("note.copied")

    def on_export(self):
        sel = self.tree.selection()
        if not sel:
            return
        entry_id = sel[0]
        if self.engine.audio_path(entry_id) is None:
            messagebox.showinfo(t("export.title"), t("export.no_audio"))
            return
        folder = self.engine.settings.get("export_dir") or ""
        dest = filedialog.asksaveasfilename(
            parent=self.root, title=t("export.title"), defaultextension=".mp3",
            filetypes=[("MP3", "*.mp3")],
            initialfile=self.engine.default_export_name(entry_id),
            initialdir=folder if os.path.isdir(folder) else None,
        )
        if not dest:
            return
        self.engine.update_settings(export_dir=os.path.dirname(dest))
        self.set_note("export.working")
        threading.Thread(target=self.export_worker, args=(entry_id, dest), daemon=True).start()

    def export_worker(self, entry_id, dest):
        """変換は別スレッドで行い、結果は poll() 経由で画面に出す。"""
        try:
            self.engine.export_mp3(entry_id, dest)
            self.engine.events.put(("export", True, dest))
        except Exception as e:
            eng.log(self.engine.base, f"export mp3 failed: {type(e).__name__}: {e}")
            self.engine.events.put(("export", False, f"{type(e).__name__}: {e}"))

    def on_replay(self):
        sel = self.tree.selection()
        if sel:
            self.engine.replay(sel[0])

    @staticmethod
    def model_label(h):
        if not h.get("model"):
            return t("dash")  # 生成していないもの（除外・破棄）と、この列ができる前の履歴
        if h.get("regen_of"):
            return t("model.regen", model=h["model"])  # 履歴から、モデルや声を変えて作り直したもの
        if h.get("req_model") == h["model"]:
            return t("model.requested", model=h["model"])  # 送り手がメッセージで指定したモデル
        return h["model"]

    @staticmethod
    def voice_label(h, labels):
        """実際に使った声。labels は voice_column_labels() の結果。"""
        voice = h.get("reference_id")
        if voice is None:
            return t("dash")  # 生成していないもの（除外・破棄・コマンド）と、声を記録する前の履歴
        if not voice:
            return t("voice.default")  # 声を指定せずに作ったもの（Fish 側の既定の声）
        if eng.irodori.is_irodori(h.get("model")):
            name = os.path.splitext(str(voice))[0]  # Irodori は参照音声のファイル名
            return (name[:-6] if name.lower().endswith(".voice") else name)[:24]  # me.voice.gguf は me
        return labels.get(voice) or short_voice(str(voice))  # リストから消した声は短い ID

    def gen_time_width(self, least):
        """所要時間の列の幅。ふだん出るいちばん長い値と見出しが収まるように、フォントの実測から決める。

        決め打ちの幅だと、既定のフォントが大きい Mac では値が切れる。least より狭くはしないので、
        収まっていた環境（Windows）の見た目は変わらない。
        """
        from tkinter import font
        widest = self.gen_time_label({"gen_sec": 888.8, "cached": True})
        need = least
        for name, text in (("TkDefaultFont", widest), ("TkHeadingFont", t("col.gen_time"))):
            try:
                need = max(need, font.nametofont(name, root=self.root).measure(text) + 12)  # 12 は左右の余白
            except tk.TclError:
                pass  # そのフォントが無い環境では、もとの幅のまま
        return need

    @staticmethod
    def gen_time_label(h):
        """受け取ってから音声ができるまでの時間。残っていた音声を鳴らしたものは、それも分かるように出す。"""
        sec = h.get("gen_sec")
        if sec is None:
            # 生成していないもの（除外・破棄・コマンド）と、時間を記録する前の履歴は「—」
            return t("gen_time.cache") if h.get("cached") else t("dash")
        return t("gen_time.then_cache" if h.get("cached") else "gen_time.sec", sec=f"{sec:.2f}")  # 時間は、どこでも小数2桁

    @staticmethod
    def source_label(h):
        key = "source." + str(h.get("source"))
        # source が無いのは、この列ができる前の履歴。経路は分からない
        return t(key) if key in i18n.STRINGS else t("dash")

    @staticmethod
    def status_label(h):
        key = "status." + str(h.get("status"))
        label = t(key) if key in i18n.STRINGS else str(h.get("status"))
        # あとから本文・タグ・見出しを書き換えた行は、一覧で分かるようにする
        return t("status.edited_mark", status=label) if h.get("edited") else label

    @staticmethod
    def text_label(h):
        """「テキスト」の列。本文をそのまま全文（<whisper> などのタグも）。1行の欄なので改行だけ空白にする。

        送り手が見出し（title）を付けたものは、詳細を開かなくても見えるように先頭に出す。
        """
        text = h["text"].replace("\r", "").replace("\n", " ")
        title = h.get("title")
        return t("history.titled", title=title, text=text) if isinstance(title, str) and title else text

    def refresh_history(self):
        sel = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        with self.engine.lock:
            items = list(self.engine.history)
        voices = voice_column_labels(self.engine.voice_list())
        for h in reversed(items):  # 新しいものを上に
            self.tree.insert(
                "", "end", iid=h["id"],
                values=(
                    h["time"],
                    # コマンドの行（発話 ON/OFF・音量など）にはタグが無い
                    t("command.label") if h.get("kind") == "command"
                    else self.engine.category_label(h["category"]),
                    self.source_label(h),
                    # アプリの画面で書いた文章と、共有フォルダのファイルには送信元が無い
                    h.get("ip") or t("dash" if h.get("source") in ("app", "shared") else "unknown_ip"),
                    self.model_label(h),
                    self.voice_label(h, voices),
                    self.gen_time_label(h),
                    self.status_label(h),
                    self.text_label(h),
                ),
            )
        if sel and self.tree.exists(sel[0]):
            self.tree.selection_set(sel[0])
        self.show_detail()  # 編集した直後など、選んだままの行の中身が変わっていることがある

    def refresh_voice_column(self):
        """声の名前が変わったとき、「声」の列だけを書き直す（選んだ行とスクロールの位置は保つ）。"""
        with self.engine.lock:
            items = list(self.engine.history)
        voices = voice_column_labels(self.engine.voice_list())
        for h in items:
            if self.tree.exists(h["id"]):  # まだ一覧に出していない行は、refresh_history() で出る
                self.tree.set(h["id"], "voice", self.voice_label(h, voices))

    # ---- エンジンからの通知 ----
    def poll(self):
        history_changed = False
        try:
            while True:
                ev = self.engine.events.get_nowait()
                if ev[0] == "state":
                    self.state_info = (ev[1], ev[2])
                    self.show_state()
                elif ev[0] == "history":
                    history_changed = True
                elif ev[0] == "export":
                    if ev[1]:
                        self.set_note("export.done", path=ev[2])
                    else:
                        self.set_note()
                        messagebox.showerror(t("export.title"), t("export.failed", error=ev[2]))
                elif ev[0] == "settings":
                    self.load_settings_into_widgets()
                    history_changed = False  # いま作り直した
                elif ev[0] == "voices":
                    self.reload_voices()
                elif ev[0] == "ws":
                    self.ws_info = ev[1:]
                    self.show_ws()
                elif ev[0] == "shared":
                    self.show_shared()
                elif ev[0] == "irodori":
                    self.show_irodori()
                elif ev[0] == "command":
                    self.show_command_result()
        except queue.Empty:
            pass
        if history_changed:
            self.refresh_history()
        self._poll_job = self.root.after(200, self.poll)

    def copy_token(self):
        self.root.clipboard_clear()
        self.root.clipboard_append(self.ws.token)

    def on_close(self):
        self.engine.update_settings(volume=int(float(self.volume.get())))
        if self.ws is not None:
            self.ws.stop()
        if self.shared is not None:
            self.shared.stop()
        self.engine.shutdown()
        self.root.destroy()


class Composer:
    """好きな文章を書いて、その場で生成・再生する小窓。閉じるまで開いたままにできる。"""

    def __init__(self, parent, engine):
        self.engine = engine
        self.tips = []
        self.win = tk.Toplevel(parent)
        self.win.title(t("composer.title"))
        self.win.geometry("700x420")
        self.win.minsize(520, 320)
        frame = ttk.Frame(self.win, padding=8)
        frame.pack(fill="both", expand=True)

        # 下の段から先に置く（窓を縮めても、ボタンが隠れないように）
        row = ttk.Frame(frame)
        row.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Label(row, text=t("category")).pack(side="left")
        self.category = tk.StringVar()
        self.category_combo = ttk.Combobox(row, textvariable=self.category, state="readonly", width=14)
        self.category_combo.pack(side="left", padx=(4, 10))
        tip(self, self.category_combo, "tip.composer.category")
        ttk.Label(row, text=t("model")).pack(side="left")
        self.model = tk.StringVar(value=engine.settings["tts_model"])
        self.model_combo = ttk.Combobox(row, textvariable=self.model, width=16, values=model_labels(self.engine))
        self.model_combo.pack(side="left", padx=(4, 10))
        self.model_combo.bind("<<ComboboxSelected>>", self.on_model_selected)
        tip(self, self.model_combo, "tip.composer.model")
        tip(self, ttk.Button(row, text=t("composer.speak"), command=self.speak),
            "tip.composer.speak").pack(side="left")
        tip(self, ttk.Button(row, text=t("stop"), command=engine.stop_playback),
            "tip.stop").pack(side="left", padx=4)
        tip(self, ttk.Button(row, text=t("clear"), command=self.clear),
            "tip.composer.clear").pack(side="left")
        self.note = ttk.Label(frame, text=t("composer.hint"), foreground="#555555")
        self.note.pack(side="bottom", fill="x", pady=(6, 0))

        wraps = ttk.Frame(frame)
        wraps.pack(side="bottom", fill="x", pady=(4, 0))
        ttk.Label(wraps, text=t("composer.wrap")).pack(side="left")
        for opening, closing in WRAP_TAGS:
            tip(self, ttk.Button(
                wraps, text=f"{opening}…{closing}", command=lambda o=opening, c=closing: self.wrap(o, c)
            ), "tip.composer.wrap").pack(side="left", padx=(4, 0))
        tags = ttk.Frame(frame)
        tags.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Label(tags, text=t("composer.acting")).grid(row=0, column=0, sticky="w")
        for i, tag in enumerate(i18n.acting_tags()):
            tip(self, ttk.Button(tags, text=tag, command=lambda x=tag: self.insert(x)),
                "tip.composer.acting").grid(
                row=i // 5, column=1 + i % 5, sticky="w", padx=(4, 0), pady=1
            )

        box = ttk.Frame(frame)
        box.pack(side="top", fill="both", expand=True)
        sb = ttk.Scrollbar(box)
        sb.pack(side="right", fill="y")
        self.text = tk.Text(box, height=8, wrap="char", undo=True, font=(FONT, 11),
                            yscrollcommand=sb.set)
        self.text.pack(side="left", fill="both", expand=True)
        sb.config(command=self.text.yview)
        for sequence in SPEAK_KEYS:
            self.text.bind(sequence, lambda e: (self.speak(), "break")[1])
        self.keys = []
        self._category_key = eng.FALLBACK_CATEGORY
        self.reload_categories()
        self.text.focus_set()

    def reload_categories(self):
        """タグの一覧が変わったら、カテゴリの候補を作り直す（選んでいたものは保つ）。"""
        labels = self.engine.category_labels()
        current = self.category_key()
        self.keys = list(labels)
        self.category_combo.config(values=list(labels.values()))
        if current not in labels:
            current = eng.FALLBACK_CATEGORY
        self.category.set(labels[current])
        self._category_key = current

    def category_key(self):
        i = self.category_combo.current()
        if 0 <= i < len(self.keys):
            self._category_key = self.keys[i]
        return self._category_key

    def snapshot(self):
        """言語の切り替えで窓を作り直すときに、書きかけの中身を持ち越す。"""
        return {"text": self.text.get("1.0", "end-1c"), "category": self.category_key(),
                "model": self.model.get()}

    def restore(self, draft):
        self.text.insert("1.0", draft["text"])
        labels = self.engine.category_labels()
        if draft["category"] in labels:
            self._category_key = draft["category"]
            self.category.set(labels[draft["category"]])
        self.model.set(draft["model"])

    def on_model_selected(self, _event=None):
        i = self.model_combo.current()
        if i >= 0:  # 補足を外したモデル名だけを欄に入れる
            self.model.set(MODEL_PRESETS[i][0])
            self.model_combo.selection_clear()

    def insert(self, tag):
        self.text.insert("insert", tag)
        self.text.focus_set()

    def wrap(self, opening, closing):
        try:
            first, last = self.text.index("sel.first"), self.text.index("sel.last")
        except tk.TclError:  # 何も選んでいない: 空の対を入れて、間にカーソルを置く
            self.text.insert("insert", opening + closing)
            self.text.mark_set("insert", f"insert-{len(closing)}c")
        else:
            self.text.insert(last, closing)
            self.text.insert(first, opening)
        self.text.focus_set()

    def clear(self):
        self.text.delete("1.0", "end")
        self.note.config(text="")
        self.text.focus_set()

    def speak(self):
        text = self.text.get("1.0", "end-1c")
        model = self.model.get().strip()
        if model == self.engine.settings["tts_model"]:
            model = None  # 設定と同じなら、指定なしとして扱う
        try:
            self.engine.compose(text, self.category_key(), model)
        except ValueError as e:
            self.note.config(text=str(e), foreground="#b00020")
            return
        self.note.config(text=t("composer.sent"), foreground="#555555")


class EntryEditor:
    """履歴の1件の、タグ・タイトル・本文を編集する小窓。

    保存するとエンジンが元の本文とタグを控える（engine.edit_entry）。「保存して読み上げる」は、
    保存したうえで、その1件をフィルタに関係なく今すぐ読み上げる。
    """

    def __init__(self, parent, engine, entry, set_note=lambda *a, **k: None):
        self.engine = engine
        self.entry_id = entry["id"]
        self.set_note = set_note  # メイン画面の一言（保存の結果を出す）
        self.tips = []
        self.win = tk.Toplevel(parent)
        self.win.title(t("edit.title"))
        self.win.geometry("680x400")
        self.win.minsize(480, 300)
        self.win.transient(parent)
        frame = ttk.Frame(self.win, padding=8)
        frame.pack(fill="both", expand=True)

        # 下の段から先に置く（窓を縮めても、ボタンが隠れないように）
        buttons = ttk.Frame(frame)
        buttons.pack(side="bottom", fill="x", pady=(8, 0))
        tip(self, ttk.Button(buttons, text=t("edit.save"), command=self.save),
            "tip.edit.save").pack(side="left")
        tip(self, ttk.Button(buttons, text=t("edit.save_speak"), command=lambda: self.save(speak=True)),
            "tip.edit.save_speak").pack(side="left", padx=4)
        ttk.Button(buttons, text=t("cancel"), command=self.win.destroy).pack(side="right")
        self.note = ttk.Label(frame, text="", foreground="#b00020", wraplength=640)
        self.note.pack(side="bottom", fill="x", pady=(6, 0))
        ttk.Label(frame, text=t("edit.hint"), foreground="#555555",
                  wraplength=640).pack(side="bottom", fill="x", pady=(6, 0))

        form = ttk.Frame(frame)
        form.pack(side="top", fill="x")
        ttk.Label(form, text=t("edit.tag")).pack(side="left")
        labels = engine.category_labels()
        self.keys = list(labels)
        self.category = tk.StringVar()
        self.category_combo = ttk.Combobox(form, textvariable=self.category, state="readonly", width=14,
                                           values=list(labels.values()))
        self.category_combo.pack(side="left", padx=(4, 10))
        tip(self, self.category_combo, "tip.edit.tag")
        # 消されたタグの行は、キーがそのまま出る。選び直さなければ、タグは元のまま
        self.category.set(labels.get(entry["category"], engine.category_label(entry["category"])))
        ttk.Label(form, text=t("edit.heading")).pack(side="left")
        self.title = tk.StringVar(value=entry.get("title") or "")
        heading = ttk.Entry(form, textvariable=self.title)
        heading.pack(side="left", fill="x", expand=True, padx=(4, 0))
        tip(self, heading, "tip.edit.heading")

        ttk.Label(frame, text=t("edit.text")).pack(side="top", anchor="w", pady=(8, 2))
        box = ttk.Frame(frame)
        box.pack(side="top", fill="both", expand=True)
        sb = ttk.Scrollbar(box)
        sb.pack(side="right", fill="y")
        self.text = tk.Text(box, height=8, wrap="char", undo=True, font=(FONT, 11), yscrollcommand=sb.set)
        self.text.pack(side="left", fill="both", expand=True)
        sb.config(command=self.text.yview)
        self.text.insert("1.0", entry["text"])
        self.text.edit_reset()  # 最初の中身を、元に戻す（Ctrl+Z）で消せないように
        self.text.focus_set()

    def category_key(self):
        """選んでいるタグのキー。選び直していない（一覧に無い表示のまま）なら None。"""
        i = self.category_combo.current()
        return self.keys[i] if 0 <= i < len(self.keys) else None

    def snapshot(self):
        """言語の切り替えで窓を作り直すときに、書きかけの中身を持ち越す。"""
        return {"id": self.entry_id, "text": self.text.get("1.0", "end-1c"),
                "category": self.category_key(), "title": self.title.get()}

    def restore(self, draft):
        self.text.delete("1.0", "end")
        self.text.insert("1.0", draft["text"])
        labels = self.engine.category_labels()
        if draft["category"] in labels:
            self.category.set(labels[draft["category"]])
        self.title.set(draft["title"])

    def save(self, speak=False):
        """保存する。speak なら、続けてその1件を今すぐ読み上げる（フィルタの設定は変えない）。"""
        try:
            changed = self.engine.edit_entry(
                self.entry_id, text=self.text.get("1.0", "end-1c"),
                category=self.category_key(), title=self.title.get(),
            )
        except ValueError as e:
            self.note.config(text=str(e))
            return False
        if speak:
            self.engine.speak_now(self.entry_id)
        self.set_note("note.edited" if changed else "note.edit_unchanged")
        self.win.destroy()
        return True


class TagEditor:
    """タグ（カテゴリ）の追加・削除・表示名の変更・並べ替えをする小窓。変更はすぐ保存される。"""

    def __init__(self, parent, engine):
        self.engine = engine
        self.tips = []
        self.win = tk.Toplevel(parent)
        self.win.title(t("tags.title"))
        self.win.geometry("480x410")
        self.win.transient(parent)
        frame = ttk.Frame(self.win, padding=8)
        frame.pack(fill="both", expand=True)
        self.tree = ttk.Treeview(frame, columns=("key", "label"), show="headings",
                                 selectmode="browse", height=9)
        self.tree.heading("key", text=t("tags.col_key"))
        self.tree.heading("label", text=t("tags.col_label"))
        self.tree.column("key", width=190)
        self.tree.column("label", width=230)
        self.tree.pack(fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", lambda e: self.on_select())

        form = ttk.Frame(frame)
        form.pack(fill="x", pady=(8, 0))
        ttk.Label(form, text=t("tags.key")).grid(row=0, column=0, sticky="w")
        self.key = tk.StringVar()
        tip(self, ttk.Entry(form, textvariable=self.key, width=18),
            "tip.tags.key").grid(row=0, column=1, padx=4)
        ttk.Label(form, text=t("tags.label")).grid(row=0, column=2, sticky="w")
        self.label = tk.StringVar()
        tip(self, ttk.Entry(form, textvariable=self.label, width=22),
            "tip.tags.label").grid(row=0, column=3, padx=4)

        buttons = ttk.Frame(frame)
        buttons.pack(fill="x", pady=(8, 0))
        for text, cmd, hint in (
            (t("tags.add"), lambda: self.add(self.key.get(), self.label.get()), "tip.tags.add"),
            (t("tags.rename"), lambda: self.rename(self.selected(), self.label.get()), "tip.tags.rename"),
            (t("tags.delete"), lambda: self.delete(self.selected()), "tip.tags.delete"),
            ("↑", lambda: self.move(self.selected(), -1), "tip.tags.move"),
            ("↓", lambda: self.move(self.selected(), 1), "tip.tags.move"),
        ):
            tip(self, ttk.Button(buttons, text=text, command=cmd), hint).pack(side="left", padx=(0, 4))
        ttk.Button(buttons, text=t("close"), command=self.win.destroy).pack(side="right")
        self.note = ttk.Label(frame, text="", foreground="#b00020", wraplength=450)
        self.note.pack(fill="x", pady=(6, 0))
        ttk.Label(
            frame, wraplength=450, foreground="#555555",
            text=t("tags.help", label=engine.category_label(eng.FALLBACK_CATEGORY),
                   key=eng.FALLBACK_CATEGORY),
        ).pack(fill="x", pady=(4, 0))
        self.reload()

    def labels(self):
        """保存されているままの {キー: 表示名}（編集の元にする）。"""
        return dict(self.engine.settings["category_labels"])

    def selected(self):
        sel = self.tree.selection()
        return sel[0] if sel else None

    def reload(self):
        sel = self.selected()
        self.tree.delete(*self.tree.get_children())
        for key, label in self.engine.category_labels().items():
            self.tree.insert("", "end", iid=key, values=(key, label))
        if sel and self.tree.exists(sel):
            self.tree.selection_set(sel)

    def on_select(self):
        key = self.selected()
        if key:
            self.key.set(key)
            self.label.set(self.engine.category_label(key))

    def apply(self, labels, select=None):
        try:
            self.engine.set_category_labels(labels)
        except ValueError as e:
            self.note.config(text=str(e))
            return False
        self.note.config(text="")
        self.reload()
        if select and self.tree.exists(select):
            self.tree.selection_set(select)
        return True

    def add(self, key, label):
        key, labels = key.strip(), self.labels()
        if key in labels:
            self.note.config(text=t("tags.exists", key=key))
            return False
        labels[key] = label
        return self.apply(labels, key)

    def rename(self, key, label):
        labels = self.labels()
        if key not in labels:
            self.note.config(text=t("tags.select"))
            return False
        if not label.strip():
            self.note.config(text=t("tags.label_required"))
            return False
        labels[key] = label
        return self.apply(labels, key)

    def delete(self, key):
        labels = self.labels()
        if key not in labels:
            self.note.config(text=t("tags.select"))
            return False
        if key == eng.FALLBACK_CATEGORY:
            self.note.config(text=t("tags.fallback", key=key))
            return False
        del labels[key]
        return self.apply(labels)

    def move(self, key, delta):
        keys = list(self.labels())
        if key not in keys:
            self.note.config(text=t("tags.select"))
            return False
        i = keys.index(key)
        j = max(0, min(len(keys) - 1, i + delta))
        keys.insert(j, keys.pop(i))
        labels = self.labels()
        return self.apply({k: labels[k] for k in keys}, key)


class VoiceEditor:
    """声のリストの名前付けと削除をする小窓。変更はすぐ保存される。

    ID を足すボタンは無い（一度使った声は自動で入る）。
    """

    def __init__(self, parent, engine):
        self.engine = engine
        self.tips = []
        self.editing = None  # 名前の欄に出している声の ID
        self.win = tk.Toplevel(parent)
        self.win.title(t("voices.title"))
        self.win.geometry("560x360")
        self.win.transient(parent)
        frame = ttk.Frame(self.win, padding=8)
        frame.pack(fill="both", expand=True)
        # 下の段から先に置く（窓を縮めても、ボタンが隠れないように）
        ttk.Label(frame, wraplength=530, foreground="#555555",
                  text=t("voices.help")).pack(side="bottom", fill="x", pady=(4, 0))
        self.note = ttk.Label(frame, text="", foreground="#b00020", wraplength=530)
        self.note.pack(side="bottom", fill="x", pady=(6, 0))
        form = ttk.Frame(frame)
        form.pack(side="bottom", fill="x", pady=(8, 0))
        ttk.Label(form, text=t("voices.name")).pack(side="left")
        self.name = tk.StringVar()
        entry = ttk.Entry(form, textvariable=self.name, width=24)
        entry.pack(side="left", padx=4)
        entry.bind("<Return>", lambda _e: self.rename())
        tip(self, entry, "tip.voices.name")
        tip(self, ttk.Button(form, text=t("voices.rename"), command=self.rename),
            "tip.voices.rename").pack(side="left")
        ttk.Button(form, text=t("close"), command=self.win.destroy).pack(side="right")
        # 名前の保存と間違えて押さないように、離して置く
        tip(self, ttk.Button(form, text=t("voices.delete"), command=self.delete),
            "tip.voices.delete").pack(side="right", padx=(0, 12))

        box = ttk.Frame(frame)
        box.pack(side="top", fill="both", expand=True)
        self.tree = ttk.Treeview(box, columns=("name", "id"), show="headings", selectmode="browse", height=8)
        self.tree.heading("name", text=t("voices.name"))
        self.tree.heading("id", text=t("voices.col_id"))
        self.tree.column("name", width=200)
        self.tree.column("id", width=300)
        sb = ttk.Scrollbar(box, command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y")
        self.tree.pack(side="left", fill="both", expand=True)
        self.tree.bind("<<TreeviewSelect>>", lambda _e: self.on_select())
        self.reload()

    def selected(self):
        """選んでいる行の {"name", "id"}。無ければ None。"""
        sel = self.tree.selection()
        return next((v for v in self.engine.voice_list() if sel and v["id"] == str(sel[0])), None)

    def reload(self):
        sel = self.tree.selection()
        self.tree.delete(*self.tree.get_children())
        for v in self.engine.voice_list():
            self.tree.insert("", "end", iid=v["id"], values=(v["name"] or t("dash"), v["id"]))
        if sel and self.tree.exists(sel[0]):
            self.tree.selection_set(sel[0])

    def on_select(self):
        voice = self.selected()
        # 一覧を作り直しただけ（新しい声が届いたなど）なら、書きかけの名前を消さない
        if voice and voice["id"] != self.editing:
            self.editing = voice["id"]
            self.name.set(voice["name"])
            self.note.config(text="")

    def rename(self):
        voice = self.selected()
        if voice is None:
            self.note.config(text=t("voices.select"))
            return
        self.engine.rename_voice(voice["id"], self.name.get())
        self.note.config(text="")
        self.reload()

    def delete(self):
        voice = self.selected()
        if voice is None:
            self.note.config(text=t("voices.select"))
            return
        if voice["id"] == self.engine.settings["tts_reference_id"]:
            self.note.config(text=t("voices.in_use"))
            return
        shown = f"{voice['name']} ({voice['id']})" if voice["name"] else voice["id"]
        if not messagebox.askyesno(t("voices.delete"), t("voices.confirm", voice=shown),
                                   parent=self.win, default="no", icon="warning"):
            return
        self.engine.remove_voice(voice["id"])
        self.editing = None
        self.name.set("")
        self.note.config(text="")
        self.reload()


def main():
    if already_running():
        eng.log(eng.BASE, "already running, exiting")
        return 0
    engine = eng.Engine()
    ws = None
    if engine.settings["ws_enabled"]:
        from ws_server import WsServer
        ws = WsServer(engine)
    from shared_folder import SharedFolder
    shared = SharedFolder(engine)
    root = tk.Tk()
    App(root, engine, ws, shared)
    if "--minimized" in sys.argv:
        root.iconify()
    engine.start()
    shared.start()
    if ws is not None:
        ws.start()
    eng.log(eng.BASE, f"app started ({eng.APP_TITLE})")
    root.mainloop()
    eng.log(eng.BASE, "app exited")
    return 0


if __name__ == "__main__":
    sys.exit(main())
