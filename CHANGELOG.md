# Changelog

日本語版: [CHANGELOG.ja.md](CHANGELOG.ja.md)

What changed in each version of yomiage-tagvoice, newest first. The version you are running is shown in the window title and in the first line the app writes to `logs/app.log` at startup.

Each version lists what was **Added**, **Changed** or **Fixed**. "Take care when updating" marks the few changes that need you to do something.

## 0.14.0 (2026-12-23)

The history becomes a log you can correct and pick up from later: edit a row, speak a message that was filtered out, and see a title, a sender name and extra details that the sender attached. Nothing needs to be done when updating, and senders need no change.

### Added

- **Edit a history row.** Select a row and press the new **Edit…** button beside the box under the history, or right-click the row and choose **Edit…**. You can change its tag, its title and its text. Double-click still replays. Command rows cannot be edited.
- **The original is kept.** The first time a row is edited, the app stores its original text and tag (`original_text` and `original_category` in `history.json`, with `edited` and `edited_at`) and does not overwrite them on later edits. An edited row says "· edited" in the Status column, and the box under the history shows when it was edited and the original text and tag.
- **The edited text is what is spoken afterwards.** When the text changes, the cached audio of that row is discarded, so old audio is never played for new text; the next play generates it again. Changing only the tag or the title keeps the audio.
- **Save and speak.** The edit window has a second button that saves and then speaks that one row once, right away, whatever the tag filter, the speech switch and the row's status ("Filtered out", "Discarded (speech off)") are. The filter settings are not changed. So a message that arrived as chat and turned out to be a question can be retagged and heard.
- **Speak now** in the right-click menu does the same without editing, on any row that is not a command.
- **Optional `title`, `from` and `meta` in a message**, on every route (HTTP, WebSocket, queue folder, shared folder). `title` is a short heading (up to 200 characters; longer ones are cut), `from` the sender's name (up to 64 characters), and `meta` a JSON object with any extra details (ignored when its JSON text is longer than 2,000 characters). None of them is read aloud. A value of the wrong type is ignored and the message is still accepted, so existing senders keep working.
- **The title is visible in the history list**, in front of the text (`«title» text`). The box under the history shows the title, the sender's name and `meta` as formatted JSON.
- [AGENTS.md](AGENTS.md) and the README describe the new fields for agents that send messages.

### Changed

- The box under the history is two lines taller and has a scroll bar, because it now shows more than the text.
- A row made by **Replay with another model or voice** carries the title, sender name and `meta` of the row it was made from.
- `history.json` written by earlier versions loads as before: rows without the new fields are treated as not edited, with no title, sender or `meta`.

## 0.13.0 (2026-12-19)

Irodori models can now be used on a Mac, through irodori-cpu. Nothing changes on Windows, and nothing needs to be done when updating.

### Added

- **Irodori on macOS, through [irodori-cpu](https://github.com/nyosegawa/irodori-cpu).** On a Mac, a message for an `irodori` model is now made by irodori-cpu on the CPU: no GPU and no Irodori-TTS folder are needed. Install irodori-cpu yourself; the app finds it in `PATH` or `~/.local/bin`, or you can choose it in the Irodori-TTS section (**irodori-cpu program**, saved as the new setting `irodori_cpu_bin`). How to set it up is in the README: [On macOS: irodori-cpu](README.md#on-macos-irodori-cpu).
- **The same five model names work on a Mac**, so senders need no change. There they stand for irodori-cpu's models: `irodori-mf-int8` is the MeanFlow model (the one to start with), `irodori-pdd4` and `irodori-pdd2` the distilled ones, and `irodori` and `irodori-int8` both the original v5-Small model. The Model drop-down shows this on a Mac.
- **A voice file for the Mac.** In the Irodori-TTS section, **Voice file** takes an irodori-cpu voice file (`.voice.gguf`) or a WAVE recording of up to 120 seconds, from which the app has irodori-cpu make a voice file once. With none, the model picks the voice and it can change from sentence to sentence.
- On a Mac, everything else about Irodori works as on Windows: nothing is loaded at startup, only one model is loaded at a time, Keep loaded and Release free the memory (about 1.8 GiB), the State line and `get_status` show what is loaded, acting tags become the reading instructions, and the history shows the generation time. If irodori-cpu is not installed, such a message fails on its own with the reason shown, and Fish Audio keeps working.
- **[docs/MODELS.md](docs/MODELS.md) has a macOS section**: what each name runs, the start time, speed and memory measured with irodori-cpu v0.2.0 on a MacBook Air (Apple M5, 24 GB, macOS 27.2), and which model to choose on a Mac. For reference it also records irodori-cpu on a Windows PC through WSL2; the app does not use that route, and Irodori on Windows remains the CUDA one.

- **The size of the loaded Irodori model is shown.** While a model is loaded, the State line of the Irodori-TTS section ends with its size, for example "Loaded (irodori-mf-int8), about 3.20 GiB of VRAM" on Windows or "…, about 1.80 GiB of memory" on macOS. On Windows it is the GPU memory PyTorch has reserved in the model's process, updated after loading and after each generation; it is somewhat smaller than the rise `nvidia-smi` shows, because CUDA's own share is not counted. On macOS it is the memory the irodori-cpu process uses, updated about every 10 seconds. When the size cannot be measured, nothing is shown instead of a guess. `get_status` gives the same as `resident_gib` and `resident_kind` inside `irodori`; the two keys are present only while a model is loaded and its size is known, and the rest of the reply is unchanged. This display has not yet been compared with a real GPU's readings or looked at on a real Mac.

### Changed

- The README's limitations and the agent documents now describe Irodori on both systems.

**Checked on a real Mac, in part.** A test copy of this version, taken before the size display was added, ran on a MacBook Air (Apple M5, macOS 27.2) with irodori-cpu v0.2.0 on 2026-12-19. Confirmed: the unit tests, nothing loaded at startup, generating with an acting tag (shown as played in the history, with its generation time and the voice file's name), reusing the loaded model, switching models with only one irodori-cpu process, and the automatic release after the keep time. Not checked: how the window looks, the sound by ear, the Release button, messages without a voice file, making a voice file from a WAVE recording, the message when irodori-cpu is missing, whether irodori-cpu ends when the app exits, and the size display. The details are in the README: [On macOS: irodori-cpu](README.md#on-macos-irodori-cpu). The speed and memory figures in the documents are measurements of irodori-cpu by itself.

## 0.12.0 (2026-12-19)

The main program has a new file name. **Take care when updating** if the app starts when you log on.

### Changed

- **The main program is now `yomiage_tagvoice.py`** (it was `app.py`). In a process list such as Task Manager's command-line column, Activity Monitor or `ps`, the app is now recognizable by its name instead of looking like any other `app.py`. The app itself behaves as before.
- **Take care when updating: register the start at logon again.** `app.py` no longer exists and nothing stands in for it. A Task Scheduler task or LaunchAgent registered with version 0.11.2 or earlier still points at `app.py`, so the app does not start at logon until you run `install_task.ps1` (Windows) or `install_launchagent.sh` (macOS) once more. The steps are in the README: [After updating from 0.11.2 or earlier](README.md#after-updating-from-0112-or-earlier). If you start the app by hand, or from a shortcut or script of your own, use `yomiage_tagvoice.py` there.
- Unchanged: `settings.json` (including the token), `fish.env`, the history, the name of the task (`YomiageTagvoice`) and of the LaunchAgent (`com.yomiage-tagvoice.app`), `logs/app.log`, the port and the message format. Senders need no change.

## 0.11.2 (2026-12-19)

A fix for the history on macOS, found while checking version 0.11.1 on a real Mac. Nothing needs to be done when updating.

### Fixed

- **The Gen. time column of the history was too narrow on macOS.** With the Mac's larger default font, a long value such as "888.80s → cache" did not fit in the column and was cut off. The column's width is now worked out from the font in use. On Windows the column looks the same as before. The fix was tested on Windows, and then applied to the Mac, where all 294 unit tests passed. The window itself was not looked at on the Mac.

### Changed

- **The READMEs say exactly what was checked on a real Mac** (a MacBook Air with Apple M5, macOS 27.2, on 2026-12-19) and what was not: see [macOS](README.md#macos).
- **`install_launchagent.sh` has now been tried on a real Mac** (the same MacBook Air, on 2026-12-19, with version 0.11.2). The script is unchanged. It registered the LaunchAgent, and the app started minimized by itself, answered `get_status` and spoke one test message, which the history showed as played. Not checked: the window was not looked at, nobody listened to the sound, and nobody logged out and in again, so the start at the next login itself was not seen.

## 0.11.1 (2026-12-19)

A fix for shared tokens that start with a hyphen. Nothing needs to be done when updating, and your token stays the same.

### Fixed

- **`speak.py --token` failed when the token started with `-`.** The command stopped with `argument --token: expected one argument` before sending anything, because the token was taken for another option. About one generated token in 64 starts this way. Such a token now works, both as `--token VALUE` and as `--token=VALUE`. The environment variable, `config.json` and senders that post the JSON themselves were never affected.
- **A newly generated token no longer starts with `-`**, so it is also safe with an older copy of `speak.py` and with other command-line tools. A token that already exists is kept as it is, including one that starts with `-`.

## 0.11.0 (2026-12-19)

Speech can now be made on this PC with Irodori-TTS, as an alternative to Fish Audio. It is optional: without Irodori-TTS installed, nothing changes.

### Added

- **Irodori-TTS models.** A model name that starts with `irodori` is generated on your own GPU by [Irodori-TTS](https://github.com/Aratako/Irodori-TTS), which you install separately. Five names are in the Model drop-downs and can be named in a message: `irodori` (the original model), `irodori-pdd4` and `irodori-pdd2` (distilled, faster), `irodori-int8` and `irodori-mf-int8` (int8 weights, about 3.20 GiB of VRAM instead of 5 to 6). These messages cost nothing and their text is not sent to Fish Audio. See [Irodori-TTS](README.md#irodori-tts-speech-made-on-this-pc-optional).
- **`irodori-mf-int8` uses a third-party checkpoint** (awepo/Irodori-TTS-v5-Small-MF-Quantized, MIT license), not one published by the authors of Irodori-TTS. `irodori-int8` is the official quantized release.
- **The Irodori-TTS section of the window**: the folder where Irodori-TTS is installed, the reference audio file that gives it its voice, the state (Not loaded / Loading / Loaded, with the model name), how long the model stays loaded, and a Release button.
- **The model is loaded only when needed and unloaded when idle.** Nothing is loaded at startup. Only one model is ever in VRAM: another one is loaded only after the previous model's process is confirmed gone. The loaded model is unloaded after 10 minutes without use by default (Don't keep / 5 / 10 / 30 / 60 minutes / Always). The model runs in its own process, which ends with the app.
- **Acting tags work with Irodori-TTS as a style caption.** Tags such as `[cheerfully]` and `<whisper>…</whisper>` are taken out of the text and turned into one description of how to read the whole message; without tags the reading is plain. The tags are never read aloud.
- **A comparison of every model**, Fish Audio and Irodori-TTS, with measured VRAM, load and generation times and advice on which to use: [docs/MODELS.md](docs/MODELS.md).
- `get_status` reports `irodori`: whether a model is loaded, and which.
- Three settings in `settings.json`: `irodori_dir`, `irodori_ref_wav` and `irodori_keep_min`.

### Changed

- The window is a little taller at startup, to make room for the new section.
- **Times are shown with two decimal places everywhere**, for example `0.32s`: the Gen. time column of the history and the times in `logs/app.log`. They used to have one.
- The history shows Irodori-TTS rows like any other: the model name in the Model column, the reference audio file name in the Voice column, and the time including any model loading in the Gen. time column.

## 0.10.0 (2026-12-17)

The history now shows how long each message took, from receiving it to finished audio.

### Added

- **Gen. time column in the history**, for messages from every route. The time includes any wait in the queue. "→ cache" or "Cache" means the last replay used stored audio instead of generating it again, and "—" means no audio was generated. For a message that failed, it is the time until it failed. See [History and its right-click menu](README.md#history-and-its-right-click-menu).
- The time is saved in `history.json` (`gen_sec` and `cached`), so it is still there after a restart. Messages already in the history show "—", because their time was not recorded.
- The `tts generated` line in `logs/app.log` also says how long it was since the message was received.

### Changed

- The main window opens wider to make room for the new column.

## 0.9.1 (2026-12-16)

The history now shows which voice each message was spoken in.

### Added

- **Voice column in the history.** It shows the name you gave the voice in **Voice list…**, or the start of the voice ID if it has no name. "Default" means Fish Audio's default voice, and "—" means no audio was generated or no voice was recorded. Messages already in the history show their voice too.
- Naming, renaming or removing a voice changes the column at once, without a restart.

### Changed

- The main window opens a little wider, and the Tag, Route, Sender IP and Status columns are slightly narrower, so that the Text column keeps its room.

## 0.9.0 (2026-12-16)

The app now remembers the voices you use, and can replay a past message in another voice.

### Added

- **Voice list.** Voice IDs you apply or use in the window, and voice IDs named in messages, are added to a list automatically, once each. The list is saved in `settings.json` (`voice_list`). See [The voice list](README.md#the-voice-list).
- **Names for voices.** Press **Voice list…** to name a voice. The drop-downs show the name first, with the start of the ID after it. The same window removes voices you no longer need, after asking you to confirm.
- **Replay in another voice.** The row for replaying a history entry has a voice drop-down next to the model. Audio already cached for the same text, voice and model is reused; otherwise it is generated and kept. Leave it at "Same voice as the original" to change only the model, as before.

### Changed

- The voice field is now a drop-down you can also type into, like the model field. Picking a voice applies it at once; a typed ID still needs Apply or Enter.
- Text that cannot be a voice ID (with a space in it, or longer than 100 characters) is no longer accepted in the voice field.
- "Replay with another model" is now called "Replay with another model or voice", and its button "Play with these settings".

### Fixed

- Replaying a message with another model switched to the voice in the settings if the original was made with Fish Audio's default voice (empty voice field) and the setting had been changed since. It now keeps the default voice.

## 0.8.0 (2026-12-12)

Senders can now ask the app how it is set.

### Added

- **`get_status` command.** It changes nothing and replies with the current state: whether speech is on, which tags are on (with the names shown in the window), the volume, whether something is being generated or played, how many messages are waiting, and whether the shared folder is watched. See [Asking for the current state](README.md#asking-for-the-current-state-get_status).
- The reply never contains the token, the voice ID, the API key or any folder path.
- It works over HTTP and WebSocket, the routes that can answer. A `get_status` file dropped into the shared folder is not run and is listed in the history as "Refused (no reply here)".
- `speak.py --command get_status` prints the state as one line of JSON.

### Changed

- Nothing changes for the existing commands. `get_status` requests are not added to the history, so asking often does not push real entries out.
## 0.7.0 (2026-12-12)

Senders can now operate the app, not only make it speak.

### Added

- **Commands.** A sender can switch speech on or off, switch one tag on or off, set the volume, stop what is playing, and empty the queue. These five are the whole list; the voice, the model, the token and every other setting still cannot be changed from outside. See [Commands](README.md#commands-speech-onoff-tags-volume-stop-clear-queue).
- Over HTTP and WebSocket a command runs at once and the reply says what happened.
- **Allow commands from the shared folder**, a new checkbox in the Shared folder section. It is off by default: commands that arrive through the shared folder are refused until you tick it, because that route has no token.
- Commands appear in the history, with the Tag column showing "Command" and the status "Done" or "Refused (not allowed)", so you can see afterwards who changed what.
- The sender command `speak.py` can send commands: `--command`, `--value` and `--tag`.

### Changed

- The window follows a command immediately: the checkboxes and the volume slider move to the new values.
- A message whose `type` is something other than `speak` or `command` is now refused instead of being spoken. Messages without `type` work exactly as before.
- The main window opens slightly taller to make room for the new checkbox.

## 0.6.0 (2026-12-12)

A way in for senders that cannot reach the PC over the network, and explanations for every control.

### Added

- **Shared folder.** The app can watch a folder that a sync service (Google Drive, Dropbox, OneDrive and the like) copies to the PC, and speak the JSON files that appear in it, one file per message. You choose the folder, switch it on or off, and set how often it is checked (1 to 60 seconds) in the window. It is off by default. See [Shared folder](README.md#4-shared-folder-google-drive-and-the-like).
- Each file is spoken once, even after a restart or when the sync service delivers it twice. Files older than 15 minutes are skipped, and message files are tidied out of the folder an hour after they were written (this can be switched off).
- **Tooltips.** Rest the mouse on a control for half a second and a short explanation appears: what it does and what side effects it has. They cover the main window, the tag editor and the writing window, in English and Japanese.
- `speak.py --folder` writes a message into the shared folder instead of sending it over HTTP.
- A diagram of how the app works and a short demo video in the READMEs.

### Changed

- The history shows "Shared folder" in the Route column for messages that came this way.

## 0.5.0 (2026-12-12)

Finishes the rename to yomiage-tagvoice and makes the app usable from any AI agent.

### Added

- **`AGENTS.md`**, a starting page for AI agents: what the app is, the rules to follow, and the exact JSON to send.
- The setup guide for agents (`docs/AGENT_GUIDE.md`) is no longer tied to one product. Its instruction block can be pasted into `CLAUDE.md`, `AGENTS.md`, `GEMINI.md` and similar files.
- A migration guide, [docs/MIGRATION.md](docs/MIGRATION.md), for moving a setup made under the old name.

### Changed

- **Take care when updating:** the sender command no longer reads the settings saved under the old name (ai-voice-speaker). It reads only `YOMIAGE_TAGVOICE_URL`, `YOMIAGE_TAGVOICE_TOKEN` and `~/.config/yomiage-tagvoice/config.json`. If you set the sender up before 0.4.0, follow the migration guide.

## 0.4.0 (2026-12-12)

### Changed

- **The app is now called yomiage-tagvoice.** It was called AI Voice Speaker (ai-voice-speaker) before. The window title, the documents, the sender command and the names used for starting at logon all use the new name. The old repository address redirects to the new one.
- In this version the sender command still accepted the old environment variables and config file; that was removed in 0.5.0.

## 0.3.0 (2026-12-12)

### Added

- **macOS support**, from the same source as Windows. Sound is played with the `afplay` command that comes with macOS, and `install_launchagent.sh` makes the app start at login. It was released untested and confirmed on a real Mac shortly afterwards.
- Screenshots and a fuller tour of the window in the READMEs. The screenshots show made-up sample data only.

## 0.2.0 (2026-12-12)

### Added

- **English and Japanese interface.** Choose the language in the Language drop-down; the window changes at once, without a restart, and the choice is saved. English is the default. Before this version the window was in Japanese only.

### Changed

- The status of each history row is now stored in a form that does not depend on the language. History saved by 0.1.0 is converted automatically when it is loaded.

## 0.1.0 (2026-12-12)

The first public version, under the name AI Voice Speaker. Windows only, with a Japanese window.

### Added

- Speaks short text messages sent by an AI assistant, using Fish Audio for the voice.
- Three ways to send text: HTTP, WebSocket, and a watched folder. HTTP and WebSocket are protected by a shared token.
- **Tags** on each message (report, chat, question, alert and so on) and a filter for which tags are spoken. The tags can be added, renamed, deleted and reordered in the window.
- Volume, stop, and clear queue. A switch for speech as a whole, with the option to hold messages while it is off.
- The voice and the model can be set in the window, in `settings.json`, or per message.
- **History** of what was received, with replay, replay with another model, copying the text, and export as MP3.
- **Write and speak**: a window for typing text and speaking it on the spot, with buttons that insert acting tags.
- The version number, shown in the window title and the startup log.
- `client/speak.py`, a sender command that needs nothing beyond Python, and a setup guide for AI assistants.
