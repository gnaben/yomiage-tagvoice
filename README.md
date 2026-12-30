# yomiage-tagvoice

日本語版: [README.ja.md](README.ja.md)

> **To AI agents:** read [AGENTS.md](AGENTS.md) first, then follow the [agent guide](docs/AGENT_GUIDE.md) to set this up. AGENTS.md also has the exact JSON you can POST directly.

A small desktop app for Windows and macOS that speaks what your AI assistant says. An assistant running anywhere (another machine, a VM, a container) sends short text messages; the app turns each one into speech with [Fish Audio](https://fish.audio/) and plays it on this PC's speakers. Optionally, it can make the speech on this PC instead, with [Irodori-TTS](#irodori-tts-speech-made-on-this-pc-optional).

![How it works: an AI agent sends JSON (text to speak, or a command) over HTTP / WebSocket, through a shared folder, or into the queue folder; yomiage-tagvoice turns only the checked tags into speech with Fish Audio (cloud) or, optionally, Irodori-TTS on the same PC, and the audio plays on the PC speakers](docs/images/diagram-en.png)

https://github.com/user-attachments/assets/b2e79d1e-923d-410b-bf89-8b6f7bfc38f5

*▶ [Watch the demo (23 seconds, with sound)](https://github.com/user-attachments/assets/b2e79d1e-923d-410b-bf89-8b6f7bfc38f5). It plays inline, right here on this page. An agent sends JSON over WebSocket: the app takes a message and speaks it, a command switches the "chat" tag off (the checkbox follows, and the next chat message stays silent), another command switches it back on, and at the end a tooltip appears over a control. It is shown in real time, not sped up: in this recording speech started 1.2 to 2.2 seconds after sending (that includes generating the voice), and a command showed in the window after about 0.1 second. The sender side is a mock-up of what was really sent; the app window and the voice are real, and everything shown is made-up sample data. Where no direct connection is possible, the [shared folder](#4-shared-folder-google-drive-and-the-like) route does the same job more slowly. There is also a [Japanese version](https://github.com/user-attachments/assets/6b9da7fa-6fff-4401-b298-6437096a988b).*

**Updating from version 0.11.2 or earlier:** in version 0.12.0 the main program was renamed from `app.py` to `yomiage_tagvoice.py`, so that it can be told apart from other Python programs in a process list. If the app starts when you log on, register that again once: see [After updating from 0.11.2 or earlier](#after-updating-from-0112-or-earlier).

This app was called **ai-voice-speaker** until version 0.3.0, and the old repository address redirects here. Nothing under the old name is read any more: if you set it up before the rename, follow [docs/MIGRATION.md](docs/MIGRATION.md) once.

![The main window: status and switches at the top, the tag filter, voice settings, the Irodori-TTS section, the Shared folder section, volume and buttons, and the history of spoken messages](docs/images/main-en.png)

*The main window in version 0.11.1. Everything in the screenshots on this page is made-up sample data: the voice names and IDs are invented, the sender addresses are documentation examples (192.0.2.x), and the Irodori-TTS folder, its reference audio and its "Loaded" state are examples set up for the picture.*

- Receives text over HTTP, WebSocket, a watched folder, or JSON files dropped into a shared, synced folder such as Google Drive
- The same routes accept a few [commands](#commands-speech-onoff-tags-volume-stop-clear-queue): speech on/off, a tag on/off, volume, stop, clear the queue, and `get_status` to ask how the app is set. Nothing else can be changed from outside.
- Tags on each message (report, chat, question, alert, ...) and a filter for which tags are spoken
- Volume, stop, clear queue, history with replay
- Voice and model can be changed in the window, in `settings.json`, or per message
- Write any text in the app and have it spoken on the spot, with buttons that insert acting tags
- Voices you have used are remembered in a list, where you can name them and pick them again
- Replay a past message with a different model or voice, export it as MP3, copy its text
- Hover over a control to see what it does

The window is in English or Japanese; see [Language](#language).

The version is shown in the window title (`yomiage-tagvoice v0.14.0`) and in the log at startup. It is defined in one place, `VERSION` in `engine.py`. What changed in each version is in [CHANGELOG.md](CHANGELOG.md).

## Requirements

- Windows 10 or 11, or macOS (checked on a real Mac, macOS 27.2 on Apple silicon; what was and was not confirmed is listed under [macOS](#macos)).
- Python 3.10 or later, with Tk (included in the python.org installer for both systems)
- [ffmpeg](https://ffmpeg.org/): `winget install Gyan.FFmpeg` on Windows, `brew install ffmpeg` on macOS
- A Fish Audio account and API key. Speech generation is billed by Fish Audio.
- Optional: [Irodori-TTS](#irodori-tts-speech-made-on-this-pc-optional) installed on the same PC, with a CUDA GPU, to make speech locally instead. On a Mac, [irodori-cpu](#on-macos-irodori-cpu) takes its place and no GPU is needed.

## Setup

These are the steps for Windows. For a Mac, see [macOS](#macos).

```powershell
git clone <this repository> yomiage-tagvoice
cd yomiage-tagvoice
python -m venv .venv
.venv\Scripts\pip install -r requirements.txt
copy fish.env.example fish.env
notepad fish.env                    # paste your key after FISH_API_KEY=
.venv\Scripts\pythonw.exe yomiage_tagvoice.py
```

On first start the app creates `settings.json` (including a random shared token) and the folders `queue\`, `done\`, `cache\` and `logs\`. All of these are in `.gitignore`.

To try it, send a message from the same PC:

```powershell
$env:YOMIAGE_TAGVOICE_URL = "http://127.0.0.1:8765"
$env:YOMIAGE_TAGVOICE_TOKEN = "<token>"      # the Copy token button copies it
python client\speak.py -c chat "Hello. Can you hear me?"
```

### macOS

The same source files run on both systems; the app checks the operating system when it starts and picks the right way to play sound, to prevent double starts and so on. The window (Tk) is the same.

> **Checked on a real Mac.** Version 0.11.1 was tried on 2026-12-19 on a MacBook Air (Apple M5, macOS 27.2, Homebrew Python 3.15.3 with Tk 9.1, ffmpeg 9.1), from a fresh clone.
>
> - **Confirmed**: installing (venv and `requirements.txt`); the app starts and listens on `127.0.0.1:8765`; `speak.py --command get_status` answers; one message sent to Fish Audio (`s3-pro-free`) was generated, the log recorded that playback finished, and the history showed it as played with its generation time; a message for an `irodori` model, with Irodori-TTS not installed, failed on its own with the reason in the log, and the app kept running.
> - **Not confirmed that day**: nobody listened to the sound (playback was confirmed from the log and the history only), and the window was not looked at (the display was asleep). An earlier check on 2026-12-12 covered starting the window and playback through `afplay`.
> - **Not tried**: generating speech with Irodori-TTS.
> - One unit test of 292 failed on the Mac: the history's Gen. time column was too narrow for the Mac's font. Version 0.11.2 sizes that column from the font. The fix was then applied to the same Mac (MacBook Air, Apple M5, macOS 27.2), and all 294 unit tests passed there. The window of 0.11.2 was not looked at on the Mac.
> - **Start at login (LaunchAgent)**: `sh install_launchagent.sh` was run on the same Mac on 2026-12-19, with version 0.11.2. **Confirmed**: the plist was written to `~/Library/LaunchAgents/`; `launchctl list` showed `com.yomiage-tagvoice.app` with a process ID and exit status 0; the app started by itself with `--minimized` and listened on `127.0.0.1:8765`; `get_status` answered with version 0.11.2; one test message was generated and the history showed it as played; `logs/launchagent.err.log` stayed empty. **Not confirmed**: the window was not looked at (the display was asleep and a screenshot could not be taken); nobody listened to the sound (playback was confirmed from the log and the history only); and nobody logged out and in again, so the start at the next login itself was not seen. What was seen is the start at the moment of registering (`RunAtLoad`).

```sh
brew install ffmpeg python-tk       # python-tk only if you use Homebrew's Python
git clone <this repository> yomiage-tagvoice
cd yomiage-tagvoice
python3 -m venv .venv
.venv/bin/pip install -r requirements.txt
cp fish.env.example fish.env
nano fish.env                       # paste your key after FISH_API_KEY=
.venv/bin/python3 yomiage_tagvoice.py
```

To try it from the same Mac:

```sh
export YOMIAGE_TAGVOICE_URL="http://127.0.0.1:8765"
export YOMIAGE_TAGVOICE_TOKEN="<token>"      # the Copy token button copies it
python3 client/speak.py -c chat "Hello. Can you hear me?"
```

How macOS differs from Windows:

| | Windows | macOS |
|---|---|---|
| Playback | ffmpeg converts to WAV, the Windows MCI API plays it | ffmpeg converts to WAV, `afplay` (part of macOS) plays it |
| Volume | Changes at once, even in the middle of a message | Set when a message starts; a change applies from the next message |
| Stop | Stops at once | Stops at once (the `afplay` process is ended) |
| ffmpeg | Found on `PATH` | Found on `PATH`, or in `/opt/homebrew/bin` or `/usr/local/bin` |
| Second copy of the app | Refused by a named mutex | Refused by a lock file, `.app.lock`, in the app folder |
| Right-click menu | Right button | Right button or Control-click |
| Generate and play | Ctrl+Enter | Ctrl+Return or Command+Return |
| Start at login | Task Scheduler (`install_task.ps1`) | LaunchAgent (`install_launchagent.sh`) |
| Paths in this README | `queue\`, `logs\app.log` | `queue/`, `logs/app.log` |

To start the app when you log in:

```sh
sh install_launchagent.sh
```

This writes `~/Library/LaunchAgents/com.yomiage-tagvoice.app.plist`, pointing at the Python in `.venv` and at `yomiage_tagvoice.py --minimized`, and loads it. The plist sets `PATH` to include the Homebrew folders, because programs started by `launchd` do not get your shell's `PATH`. Errors at startup go to `logs/launchagent.err.log`. To remove it:

```sh
launchctl unload ~/Library/LaunchAgents/com.yomiage-tagvoice.app.plist
rm ~/Library/LaunchAgents/com.yomiage-tagvoice.app.plist
```

macOS may ask whether Python may accept incoming network connections the first time the app listens on a non-local address.

### Getting a Fish Audio API key

1. Sign in at <https://fish.audio/>.
2. Open the API keys page (<https://fish.audio/app/api-keys/>) and create a key.
3. Put it in `fish.env` as `FISH_API_KEY=...`, or set the environment variable `FISH_API_KEY` (the variable wins if both exist).

The key is only ever sent to `api.fish.audio` in the `Authorization` header. It is not written to logs or to `settings.json`.

### Choosing a voice and a model

- **Voice**: a Fish Audio voice has an ID (the `reference_id`), the long hexadecimal string in the voice's page address. Pick a voice you have used before from the Voice (reference_id) drop-down, or paste a new ID there and press Apply. If the field is empty, no `reference_id` is sent and Fish Audio uses its default voice.
- **Model** ([comparison of all models](docs/MODELS.md)): pick one from the Model drop-down or type any model name. The drop-down lists `drama-3`, `s3-pro`, `s2.1-pro`, `s3-pro-free` and `s2.1-pro-free`. Model names and prices change; check the [Fish Audio documentation](https://docs.fish.audio/) for what your account can use. To change the list, edit `MODEL_PRESETS` in `yomiage_tagvoice.py`. The names starting with `irodori` in the drop-down are not Fish Audio models: they are made on this PC by [Irodori-TTS](#irodori-tts-speech-made-on-this-pc-optional).

#### The voice list

Every voice ID you apply or use in the window, and every `voice` named in a message, is added to a list automatically (once each). The voice drop-downs show this list.

- Press **Voice list…** to give a voice a name. The drop-downs then show the name first, for example `Narrator (0a1b2c3d…)`. You can also type just the name into the field. The Voice column of the history shows the name too, and follows at once when you change it. Save an empty name to clear it.
- **Remove from list…** asks before removing. The voice set in the Voice section cannot be removed. A removed voice comes back, without its name, the next time it is used.
- The list holds up to 100 voices. When it is full, the oldest voice without a name makes room for a new one; named voices are never dropped automatically.
- A `voice` in a message still takes priority over the voice set in the app, and only adds to the list: it does not change the setting.

The model and the voice take effect from the next message, without a restart. The app does not check the values: a wrong model name or voice ID makes Fish Audio return an error and that message is marked Failed in the history. A model name that starts with `irodori` is never sent to Fish Audio.

## Irodori-TTS (speech made on this PC, optional)

Besides Fish Audio, the app can make speech with [Irodori-TTS](https://github.com/Aratako/Irodori-TTS), a Japanese text-to-speech model that runs on your own GPU. It is optional and not bundled: without it, everything else works as before. With it, a message whose model name starts with `irodori` is generated on this PC, free of charge, and its text is not sent to Fish Audio.

Setup:

1. Install Irodori-TTS yourself, following its README (clone the repository and run `uv sync` with the extra for your GPU), so that the folder holds a `.venv`. A CUDA GPU is assumed. The model files are downloaded from Hugging Face the first time each model is used.
2. In the **Irodori-TTS** section of the window, press **Choose…** next to **Irodori-TTS folder** and pick that folder.
3. Press **Choose…** next to **Reference audio** and pick a recording of the voice you want (a wav or similar, a few seconds to about 30). With no reference audio the model picks a voice itself.
4. Choose one of the models below in the Model drop-down, or name it in a message (`"model": "irodori-pdd4"`).

| Model name | What it loads | Resident VRAM | Generation |
|---|---|---|---|
| `irodori` | [Aratako/Irodori-TTS-v5-Small](https://huggingface.co/Aratako/Irodori-TTS-v5-Small), the original model (40 steps) | 5.79 GiB | 1.14 s |
| `irodori-pdd4` | [dena-ai/Irodori-TTS-v5-Small-PDD-4step](https://huggingface.co/dena-ai/Irodori-TTS-v5-Small-PDD-4step), distilled to 4 steps | 5.79 GiB | 0.36 s |
| `irodori-pdd2` | [dena-ai/Irodori-TTS-v5-Small-PDD-2step](https://huggingface.co/dena-ai/Irodori-TTS-v5-Small-PDD-2step), distilled to 2 steps | 5.21 GiB | 0.30 s |
| `irodori-int8` | [Aratako/Irodori-TTS-v5-Small-Quantized](https://huggingface.co/Aratako/Irodori-TTS-v5-Small-Quantized) `int8-weight-only`, the official int8 version of the original model (40 steps) | 3.20 GiB | 1.38 s |
| `irodori-mf-int8` | [awepo/Irodori-TTS-v5-Small-MF-Quantized](https://huggingface.co/awepo/Irodori-TTS-v5-Small-MF-Quantized) `int8-weight-only`, an int8 version of the MeanFlow model (4 steps) | 3.20 GiB | 0.38 s |

Measured on one PC (GeForce RTX 4070 Ti SUPER, Windows 11) with a line that becomes 8.76 seconds of audio; loading a model takes 12 to 17 seconds. All five run in BF16 (for the int8 models, the layers that are not quantized). **[docs/MODELS.md](docs/MODELS.md) compares every model, Fish Audio included**: load times, how the numbers were measured, what to expect of quality and emotion, and which model suits which use.

**`irodori-mf-int8` uses a third-party checkpoint.** It is not published by the authors of Irodori-TTS: it is their MeanFlow model (Aratako/Irodori-TTS-v5-Small-MF) quantized by a third party, under the MIT license. `irodori-int8` is the official quantized release, which exists only for the original model.

### On macOS: irodori-cpu

On a Mac the same model names are made by [irodori-cpu](https://github.com/nyosegawa/irodori-cpu), a runtime that runs Irodori-TTS v5 on the CPU alone. No Irodori-TTS folder and no GPU are needed. The app chooses by operating system: Windows works exactly as described above, macOS as described here. irodori-cpu has no native Windows version (its releases are for Linux and for Macs with Apple silicon; on Windows it would need WSL, which the app does not use), and Windows already has the faster GPU route, so the two are kept apart.

Setup:

1. Install irodori-cpu yourself, following its README. Its installer puts the program at `~/.local/bin/irodori-cpu`. The app finds it there or in `PATH` by itself; if it is somewhere else, press **Choose…** next to **irodori-cpu program** in the **Irodori-TTS** section (saved as `irodori_cpu_bin`).
2. Recommended: fetch the model ahead of time, for example `irodori-cpu pull irodori-tts-v5-mf`. Otherwise the first message for a model waits while irodori-cpu downloads it.
3. Recommended: make a voice file from a recording, `irodori-cpu voice ref.wav me.voice.gguf`, and pick it with **Choose…** next to **Voice file**. You can also pick the WAVE recording itself (up to 120 seconds): the app then has irodori-cpu make the voice file once, into `irodori-voices/` in the app folder. With no voice file the model picks a voice, and it can change from sentence to sentence.
4. Choose a model in the Model drop-down, or name it in a message. `irodori-mf-int8` is the one to start with.

The five model names are the same as on Windows, so senders need no change. On a Mac they stand for irodori-cpu's models:

| Model name | On macOS it runs | Memory while loaded | Generation |
|---|---|---|---|
| `irodori-mf-int8` | `irodori-tts-v5-mf` (MeanFlow) | 1.80 GiB | 0.65 to 0.70 s |
| `irodori-pdd4` | `irodori-tts-v5-pdd4` (distilled, 4 steps) | 1.82 GiB | 0.66 to 0.70 s |
| `irodori-pdd2` | `irodori-tts-v5-pdd2` (distilled, 2 steps) | 1.81 GiB | 0.55 to 0.57 s |
| `irodori` | `irodori-tts-v5` (v5-Small, the original model) | 1.85 GiB | 4.41 to 4.69 s |
| `irodori-int8` | `irodori-tts-v5`, the same as `irodori` | 1.85 GiB | 4.41 to 4.69 s |

irodori-cpu computes every model in int8 and reads its own model files (GGUF, Q8_0), so the names that differ only by quantization on Windows meet here: `irodori-int8` is the same as `irodori`, and `irodori-mf-int8` is simply the MeanFlow model. Measured with irodori-cpu v0.2.0 on a MacBook Air (Apple M5, 24 GB of memory, macOS 27.2), with a 45-character line that becomes 9.32 seconds of audio and the model already loaded; starting irodori-cpu takes 0.94 to 1.04 seconds. [docs/MODELS.md](docs/MODELS.md#on-macos-irodori-cpu) has the details.

What differs from Windows:

- The model runs in `irodori-cpu serve`, which the app starts on `127.0.0.1` with a free port and a key made for that launch. The app sends each message to its OpenAI-compatible `/v1/audio/speech`. Loading on first use, one model at a time, Keep loaded, Release and State work as described below, with memory (about 1.8 GiB) in place of VRAM. Its output is in `logs/irodori-cpu.log`.
- Voices are registered when irodori-cpu starts, so after you change the voice file the model is loaded again for the next message.
- With a voice file, the app sends the whole message at once and irodori-cpu splits it into sentences. Without one, the app sends one sentence at a time and joins the results.
- **Checked on a real Mac**, on 2026-12-19: a test copy of version 0.13.0, taken before the resident size display was added, on a MacBook Air (Apple M5, macOS 27.2) with irodori-cpu v0.2.0.
  - **Confirmed**: the 328 unit tests of that copy passed (2 skipped). Nothing was loaded at startup. A message for `irodori-mf-int8` with an acting tag loaded the model in 0.93 s and was generated in 0.59 s; the history showed it as played, with 1.65 s as its generation time and the voice file's name in the Voice column, and the tag had become the reading instructions. A second message used the loaded model again (generated in 0.43 s; 0.83 s in the history). A message for `irodori-pdd2` released the first model, loaded the new one in 0.55 s and was generated in 0.40 s (1.14 s in the history); exactly one `irodori-cpu serve` process was running, and `get_status` reported `irodori-pdd2` as loaded. With Keep loaded at 1 minute, the model was released after 1.00 minute of idling and the process was gone.
  - **Not checked**: the window was not looked at; nobody listened to the sound (playback was confirmed from the log); the Release button; messages without a voice file; making a voice file from a WAVE recording; the message shown when irodori-cpu is missing; whether irodori-cpu ends when the app exits; and the resident size display, which was added after this check. The numbers in the table above are measurements of irodori-cpu by itself, not through the app.

### Loading and releasing the model

- **Nothing is loaded when the app starts.** The model is loaded the first time an `irodori` model is used, so that message takes 12 to 17 seconds longer.
- **Only one model is ever loaded.** A message for another `irodori` model unloads the current one first, and the new one is loaded only after the old model's process is confirmed gone, so two models never share the VRAM. This holds for every way a message arrives, for replays from the history, and when a release happens while a model is loading. If the old process cannot be confirmed gone, the message fails instead of loading a second model.
- **Keep loaded** sets how long the model stays in VRAM after its last generation: Don't keep (load for every message and unload afterwards) / 5 min / 10 min / 30 min / 60 min / Always. **The default is 10 minutes.** A change takes effect at once and is saved as `irodori_keep_min`.
- **Release** unloads the model at once. Pressing it during a generation makes that one message fail.
- **State** shows Not loaded / Loading (model) / Loaded (model), or what is missing when Irodori-TTS cannot be used. `get_status` reports the same as `irodori`.
- **The size of the loaded model** follows the state while a model is loaded: `Loaded (irodori-mf-int8), about 3.20 GiB of VRAM` on Windows, `…, about 1.80 GiB of memory` on macOS, to two decimal places. On Windows it is what the model's process reports about itself after loading and after each generation: the GPU memory PyTorch has reserved in that process. That leaves out what CUDA itself takes, so it is somewhat smaller than the rise `nvidia-smi` shows and than the figures in the Windows table above. On macOS it is the resident memory (RSS) of the irodori-cpu process, read with `ps` after loading, after each generation and about every 10 seconds. When the size cannot be measured, nothing is added: the app never shows a guessed number. `get_status` gives the same value as `resident_gib`, with `resident_kind` (`"vram"` or `"memory"`); both are left out when no model is loaded or the size is unknown. The Windows figure has not been compared with a real GPU's readings yet, and the display has not been looked at on a real Mac.
- On Windows the model runs in a separate process (`irodori_worker.py`, started with the Python of Irodori-TTS's `.venv`). Unloading ends that process, which is what frees the VRAM. If it dies, it is started again for the next message, and it ends when the app exits. Its output is in `logs/irodori-worker.log`.

### Voice and acting tags with Irodori-TTS

- **The voice is the reference audio file**, not a Fish Audio voice. With an `irodori` model, the Voice (reference_id) field and the `voice` in a message are not used. The Voice column of the history shows the file name.
- **Acting tags become a style caption.** Irodori-TTS takes one description of how to read (a style caption) for the whole message, so the app takes the tags out of the text and builds that description from them. Nothing of a tag is left in the text to be read aloud.

| In the message | What Irodori-TTS gets |
|---|---|
| No tag | The text as it is, with the caption `落ち着いた声で、素直で自然な読み方で` (a calm, plain, natural reading) |
| Bracket tags, e.g. `[明るく]やった！[嬉しそうに]できたよ。` | The text without the tags (`やった！ できたよ。`) and the caption `明るく、嬉しそうに、感情をたっぷり込めて`: the words inside the tags in order, then "with plenty of feeling" |
| The English tags of the writing window, e.g. `[cheerfully]` | Replaced by their Japanese counterparts (`明るく`). Any other tag goes into the caption as written |
| `<soft>…</soft>`, `<slow>…</slow>`, `<whisper>…</whisper>` | The tags are removed, the words inside stay, and `やわらかく` / `ゆっくり` / `ささやくように` is added to the caption |
| Any other angle-bracket tag, e.g. `<|phoneme_start|>` | Removed |

- A tag applies to the whole message, wherever it stands. The same tag counts once, and at most 6 go into the caption.
- A Markdown link `[words](address)` keeps its words. URLs, emoji and Markdown decoration are removed as for Fish Audio.
- Text longer than about 120 characters is split at sentence ends, generated piece by piece, and joined with short pauses.
- The caption used for each message is written to `logs/app.log`. To change the wording, edit `PLAIN_CAPTION`, `EMOTION_SUFFIX` and `WRAP_CAPTIONS` in `irodori.py`.

If Irodori-TTS cannot be used (folder not set or not found, no `.venv`, reference file missing, an unknown `irodori-…` name; on macOS: irodori-cpu not found, or no voice file could be made from the chosen recording), the message is marked Failed, the reason is shown in the Irodori-TTS section and written to `logs/app.log`, and Fish Audio models keep working.

## Sending text

A message is a JSON object. Only `text` is required.

```json
{"text": "[cheerfully] All tests passed!", "category": "report", "model": "drama-3"}
```

| Field | Meaning | When omitted |
|---|---|---|
| `text` | What to say | (required) |
| `category` | Tag key, see [Tags](#tags) | `other` |
| `model` | Model for this message only | The model set in the app |
| `voice` | Voice `reference_id` for this message only. It is also added to the app's [voice list](#the-voice-list) | The voice set in the app |
| `ts` | Sender's timestamp, any string | Time of receipt |
| `id` | Unique id of the message. Used only by the [shared folder](#4-shared-folder-google-drive-and-the-like) route, to speak each file once | The file name |
| `title` | A short heading, shown in the history list in front of the text. Up to 200 characters (longer ones are cut). Not spoken | No heading |
| `from` | The sender's name, for example the agent's name. Up to 64 characters (longer ones are cut). Shown in the box under the history. Not spoken | No sender name |
| `meta` | A JSON object with any extra details. Stored as it is and shown as formatted JSON in the box under the history. Not spoken | Nothing is stored |

`title`, `from` and `meta` are optional notes for the history; they work on all four routes. A value of the wrong type (`title` or `from` that is not a string, `meta` that is not a JSON object) or a `meta` whose JSON text is longer than 2,000 characters is ignored, and the message is still accepted and spoken.

```json
{"text": "The nightly build failed in the test step.", "category": "alert",
 "title": "Nightly build failed", "from": "ci-agent", "meta": {"job": 4182, "branch": "main"}}
```

Bracket tags such as `[cheerfully]` and angle-bracket tags such as `<whisper>...</whisper>` are passed to Fish Audio untouched; whether they have an effect depends on the model. Before speaking, the app removes URLs, emoji and Markdown decoration (`*`, backticks, leading `#` and `>`). The history keeps the original text. With an `irodori` model the tags are not read aloud either: they are taken out of the text and turned into a style caption ([details](#voice-and-acting-tags-with-irodori-tts)).

There are four ways in. All of them end up in the same queue.

### 1. HTTP (simplest)

`POST /speak` with the JSON as the body and the token in the `Authorization` header.

```bash
curl -s http://HOST:8765/speak \
  -H "Authorization: Bearer $YOMIAGE_TAGVOICE_TOKEN" \
  -H "Content-Type: application/json" \
  -d '{"text": "Deployment finished.", "category": "report"}'
```

The reply is `{"ok": true, "id": "..."}`, or `{"ok": false, "error": "..."}` with status 400 (bad message), 401 (bad token) or 413 (over 64 KB). The full specification, with Python and JavaScript examples, is in [AGENTS.md](AGENTS.md#message-format-for-sending-directly).

[`client/speak.py`](client/speak.py) wraps this in a command. It needs only the Python standard library, so you can copy that one file to the sending machine:

```bash
python3 speak.py -c question "Shall I go ahead?"
echo "text from a pipe" | python3 speak.py -c report -m drama-3
```

It reads the address and token from `--url` / `--token`, then the environment variables `YOMIAGE_TAGVOICE_URL` / `YOMIAGE_TAGVOICE_TOKEN`, then `~/.config/yomiage-tagvoice/config.json`. With `-q` it prints nothing and always exits 0, so a failed send never interrupts the caller.

### 2. WebSocket

Connect to `ws://HOST:8765/` (or `/ws`) with the same `Authorization: Bearer <token>` header, and send one JSON text frame per message. Each frame gets a reply frame, `{"ok": true, "id": "..."}` or `{"ok": false, "error": "..."}`; a bad message does not close the connection. Use this when you want to keep one connection open.

### 3. Watched folder

Any `.json` file that appears in `queue\` is read. Write to a name ending in `.part` and rename when done; `.part` files are ignored. `recv_text.py` does this for JSON arriving on standard input, which is convenient over SSH:

```bash
echo '{"text": "Hello", "category": "chat"}' | ssh windows-pc 'python C:\path\to\yomiage-tagvoice\recv_text.py'
```

### 4. Shared folder (Google Drive and the like)

For a sender that cannot reach this PC over the network at all. The sender writes each message as its own JSON file into a folder that a sync service copies to this PC (a Google Drive folder synced by Drive for desktop, Dropbox, OneDrive, Syncthing, a network share), and the app looks at the local copy of that folder every few seconds. The app never talks to the sync service itself. It only reads a folder on disk, so there is no API quota to think about.

Turn it on in the **Shared folder** section of the window: press **Choose folder…**, tick **Watch**, and set **Check every** (1 to 60 seconds, default 3). All of these are saved in `settings.json` and take effect at once. It is off by default.

The file holds the same JSON as the other routes, plus an `id`:

```json
{"id": "3f2b8c1e-6d0a-4a57-9a52-0c1d2e3f4a5b", "text": "Deployment finished.", "category": "report", "ts": "2026-01-15T09:10:00+0900"}
```

- **One message, one file.** Do not append messages to a single shared file: two writers, or a writer and the sync service, would overwrite each other.
- **File name**: `YYYYMMDD-HHMMSS-<first 8 characters of the id>.json`, for example `20260115-091000-3f2b8c1e.json`. Only names ending in `.json` are read. Names ending in `.part` or `.tmp`, names starting with `.` or `~`, and subfolders are ignored, so write under a `.part` name and rename when you can.
- **`id`**: a string unique to the message, 1 to 64 letters, digits, `.`, `_` or `-`. A UUID is a good choice. The app records every id it has handled in `shared_seen.json` in its own folder (kept for 7 days) and never speaks the same id twice, even after a restart, when the sync service delivers a file again, or when it creates a conflict copy under another name. A file without a usable `id` is told apart by its file name instead.
- **Limits**: 64 KB per file and 2,000 characters of `text`. `text` must be a non-empty string; `category`, `model` and `voice`, when present, must be strings. A file that fails these checks is noted in `logs/app.log` and left alone. A bad `title`, `from` or `meta` does not fail the file: that field alone is ignored.
- **Half-synced files**: a file that cannot be read or is not valid JSON yet is tried again on each of the next checks, five times in all, and then given up with a line in the log. If the file changes later, it is tried again.
- **Order**: by the file's modification time, then by file name.
- **Expiry**: a file whose modification time is more than 15 minutes old is never spoken. Files that piled up while the app was closed do not all play when it starts.
- **What the app does to the files**: nothing at the moment it reads them. It does not delete, move or rename a file to mark it as done; the record of what was spoken is `shared_seen.json` on this PC. One hour after a message file was written, the app deletes it from the folder so the folder does not grow for ever. It deletes only files that pass the checks above as messages and never touches anything else in the folder. Untick **Delete message files older than 1 hour from the folder** to keep them. Deleting only after the 15-minute limit has long passed means that when several PCs watch the same folder, none of them can take a message away from the others: each PC speaks each message once.
- A message picked up from the folder then goes through the same queue as every other route, so the tag filter, the speech switch, the history (Route: **Shared folder**) and per-message `model` / `voice` all work the same way. The sender gets no reply; look at the history to see what happened.

[`client/speak.py`](client/speak.py) can write these files: `python3 speak.py --folder /path/to/synced/folder -c report "Deployment finished."` (or set `YOMIAGE_TAGVOICE_FOLDER`, or `"folder"` in `config.json`). No address or token is needed in this mode.

This is not the same thing as the `queue\` folder of route 3. `queue\` is the app's own working folder on the local disk: every route ends there, files in it are read immediately and moved to `done\`. The shared folder is a place other machines also see, so the app treats it as read-mostly and keeps its bookkeeping elsewhere. Point the shared folder setting at a synced folder, never at `queue\`.

### Commands (speech on/off, tags, volume, stop, clear queue)

Besides text to speak, the app accepts a small set of commands as JSON, so that a sender can mute it, change the volume and so on. A message with `"type": "command"` is a command. A message without `type` (or with `"type": "speak"`) is text to speak, exactly as before.

```json
{"type": "command", "id": "3f2b8c1e-6d0a-4a57-9a52-0c1d2e3f4a5b", "command": "set_enabled", "value": false}
{"type": "command", "id": "9a1c0b7e-2f43-4d5a-8b6c-7d8e9f0a1b2c", "command": "set_tag", "tag": "chat", "value": false}
```

| `command` | Other fields | What it does |
|---|---|---|
| `set_enabled` | `value`: `true` / `false` | Speech on / off, the same as the **Speech on** checkbox |
| `set_tag` | `tag`: a tag key, `value`: `true` / `false` | One tag on / off in the tag filter. A tag the app does not have changes nothing and is noted in the log |
| `set_volume` | `value`: a number | Volume. Values outside 0 to 100 are pulled to the nearest end |
| `stop` | none | Stop the message being generated or played at that moment |
| `clear_queue` | none | Discard everything that is waiting |
| `get_status` | none | Read-only: changes nothing and replies with the current state. See [below](#asking-for-the-current-state-get_status) |

- **These six are all there is**, and only the first five change anything. The list is fixed in `commands.py`. The voice, the model, the language, the token, the watched folder and every other setting cannot be changed from outside.
- **Types are checked strictly.** `value` for `set_enabled` and `set_tag` must be JSON `true` or `false`; `"false"` and `0` are refused, so a mistake cannot switch something the wrong way. An unknown command or a wrong value is not run and is noted in `logs/app.log`.
- **HTTP and WebSocket: always accepted**, because the sender has already shown the token. The command runs at once, without waiting in the queue, and the reply says what happened: `{"ok": true, "command": "set_volume", "value": 40}` (the value actually set), `{"ok": true, "command": "stop", "stopped": true}`, `{"ok": true, "command": "clear_queue", "cleared": 3}`, or `{"ok": false, "error": "unknown tag: lab"}` (HTTP status 400).
- **Shared folder: only when you tick "Allow commands from the shared folder"** in the window. It is off by default, because that route has no token: with it on, anyone who can write to the folder can unmute this PC or turn its volume up. While it is unticked, a command file is not run and is listed in the history as **Refused (not allowed)**; ticking the box later does not run it. Command files otherwise follow the same rules as message files: one command per file, the same file name, the `id` is recorded so that a command runs once (also after a restart), files older than 15 minutes are ignored, half-synced files are retried, the size limit is the same, and old files are tidied away after an hour. The sender gets no reply.
- **The `queue\` folder (route 3): never.** A command file put there is moved to `done\` with `.bad` added and noted in the log. `queue\` is read only after the current message has finished, so `stop` would come too late; and if someone has made `queue\` itself reachable through a share or a sync tool, accepting commands there would be a way around the checkbox above.
- **The window follows at once.** The checkboxes and the volume slider move to the new values, and the change is saved in `settings.json` like a change made by hand.
- **Every command that ran is in the history**: the Tag column says **Command**, Route and Sender IP say where it came from, Status says **Done**, and the text is what was done, for example `set_tag chat = off`. The same line goes to `logs/app.log`. Command rows cannot be replayed.
- A command acts when it is read. `stop` stops what is playing at that moment; it does not cancel messages that are still waiting (`clear_queue` does that).
- Over HTTP and WebSocket the `id` is optional and is not used: each request is run once and answered.

#### Asking for the current state: `get_status`

`get_status` is read-only: it changes nothing, and the reply describes how the app is set at that moment. Use it to check before or after another command, or to find out why nothing is being spoken.

```json
{"type": "command", "command": "get_status"}
```

```json
{"ok": true, "command": "get_status",
 "enabled": true, "keep_when_off": false, "volume": 80,
 "tags": {"report": true, "chat": false, "question": true, "alert": true, "other": true},
 "tag_labels": {"report": "Report", "chat": "Chat", "question": "Question", "alert": "Alert", "other": "Other"},
 "state": "idle", "queue": 0,
 "shared_folder": {"enabled": false, "commands": false},
 "irodori": {"state": "unloaded", "pattern": null},
 "version": "0.14.0"}
```

| Field | Meaning |
|---|---|
| `enabled` | Speech as a whole is on (`true`) or off |
| `keep_when_off` | Messages that arrive while speech is off are held (`true`) or discarded |
| `volume` | 0 to 100 |
| `tags` | Each tag key, and whether it is ticked in the tag filter. These are the keys to use in `category` and in `set_tag` |
| `tag_labels` | The name shown in the window for each tag key, in the same order |
| `state` | `"idle"`, `"generating"` or `"playing"` |
| `queue` | How many messages are waiting |
| `shared_folder` | `enabled`: the shared folder is being watched. `commands`: commands from it are allowed |
| `version` | Version of the app |

- **The reply never contains** the token, the voice ID, the API key, the model, any folder path, the address the server listens on, or anything from the history.
- **HTTP and WebSocket only.** These are the routes that can answer. A `get_status` file dropped into the shared folder is not run, whether or not commands are allowed there, because there is nowhere to send the answer; it is listed in the history as **Refused (no reply here)**. The `queue\` folder does not take it either.
- It needs the token like everything else on those routes: without it, the state is not revealed.
- It is not written to the history, so asking often does not push real entries out; each request is noted in `logs/app.log`.
- With the sender command: `python3 speak.py --command get_status` prints the state as one line of JSON.
[`client/speak.py`](client/speak.py) sends commands too:

```bash
python3 speak.py --command set_enabled --value false
python3 speak.py --command set_tag --tag chat --value true
python3 speak.py --command set_volume --value 40
python3 speak.py --command stop
python3 speak.py --command clear_queue
python3 speak.py --command get_status
python3 speak.py --folder /path/to/synced/folder --command set_enabled --value false
```

Over HTTP it prints what the app did (`done set_volume value=40`); with `--folder` it prints the name of the file it wrote.
### What happens to a message

- Messages are spoken one at a time in arrival order. Processed files move to `done\` and are deleted after 7 days.
- A message that has waited more than 15 minutes is dropped unspoken.
- While speech is switched off, incoming messages are discarded by default (they still appear in the history). Tick **Hold messages while off** to keep them and speak them when speech is switched back on; the 15-minute limit still applies.
- Messages whose tag is filtered out are not spoken but appear in the history, where you can play them later.

## Tags

Every message carries a tag in `category`. The window has a checkbox per tag; unticked tags are not spoken.

The default tags are `report`, `chat`, `question`, `alert` and `other`. Press **Edit tags…** to add tags, delete them, change their display names or reorder them. A tag has a key (what senders write in `category`: lower-case letters, digits, `-` and `_`, up to 32 characters) and a display name (anything).

`other` is the catch-all: a message with no `category`, an unknown key or a deleted tag is treated as `other`. It can be renamed but not deleted.

![The tag editor: a list of keys and display names, with fields and buttons to add, rename, delete and reorder](docs/images/tags-en.png)

In the editor, select a row to load it into the fields below. **Add** creates a tag from the Key and Display name fields, **Rename** changes the display name of the selected tag, **Delete** removes it, and ↑ ↓ change the order in which the checkboxes appear. Every change is saved at once and the main window follows; messages already in the history keep their tag.

Tags are stored in `settings.json` under `category_labels`; the on/off state of the filter is under `categories`.

## Language

The window is in English by default. Choose 日本語 or English in the **Language** drop-down at the top right; every button, label, menu, dialog and message changes at once, with no restart. Open windows (tag editor, writing window) are redrawn too, and text you were typing is kept.

The choice is saved in `settings.json` as `"language": "en"` or `"ja"`. Editing that value while the app is running switches the window as well.

What does not change with the language:

- The text of messages, tag keys, model names and the log file (`logs\app.log` is always in English).
- Tag display names you typed yourself. The five built-in tags (Report, Chat, Question, Alert, Other) follow the language until you rename them.
- The error text returned to senders over HTTP and WebSocket.

All strings are in `i18n.py`, one entry per string with both languages side by side. To change the default language, edit `DEFAULT_LANGUAGE` in `engine.py`.

## The window

From top to bottom:

1. **Status line.** What the app is doing now (Idle, Generating, Playing) and how many messages are waiting. On the right are the two switches, **Speech on** and **Hold messages while off**, and the **Language** drop-down.
2. **Tag filter.** One checkbox per tag; an unticked tag is not spoken. The drop-down on the left holds ready-made combinations ("All", "Report only", "All but Chat", "None (mute all)", ...) built from your current tags, and shows "Custom" when the checkboxes match none of them.
3. **Voice.** The model and the voice used for messages that do not name their own. A change applies from the next message; audio already generated is not redone.
4. **Volume and buttons.** The slider also changes audio that is playing right now. **Stop** ends the current message only; **Clear queue** discards everything that is waiting.
5. **History.** The newest message is at the top. Each row shows when it arrived, its tag, how it arrived, who sent it, the model and the voice that were actually used and what became of it. Messages that were not spoken (filtered out, discarded while speech was off, failed) are listed too, so nothing disappears silently.
6. **Text box.** The full original text of the selected row, with acting tags and line breaks as they were sent.
7. **Server line.** The port the server listens on and the number of open WebSocket connections, or the reason if it could not start.

### History and its right-click menu

![Right-clicking a history row opens a menu: Replay, Replay with another model or voice, Copy text, Export as MP3](docs/images/menu-en.png)

Right-click a row (or select it and use the buttons above the list):

- **Replay** plays the stored audio again without calling Fish Audio. Double-clicking the row does the same. If the row was never spoken (for example "Filtered out"), it is generated now.
- **Speak now** speaks the row once, right away, whatever its status is. Use it to pick up a message that was not spoken: a row that says "Filtered out" or "Discarded (speech off)" is generated and played even while its tag is unticked or speech is off. The filter and the speech switch are not changed. (It does the same work as Replay; it is there under the name you look for when a message was missed.)
- **Edit…** opens a window where you can change the row's tag, title and text. The **Edit…** button beside the box under the history does the same. See [Editing a history row](#editing-a-history-row). Command rows cannot be edited or spoken, and the two items are not shown for them.
- **Replay with another model or voice** uses the model and the voice chosen in the "Replay selected with another model or voice" row. The voice starts as "Same voice as the original"; pick one from the [voice list](#the-voice-list) or type an ID to hear the same text in another voice. If audio for the same text, voice and model is already cached it is reused; otherwise it is generated and a new row marked "(regenerated)" is added, so you can compare models and voices side by side. The settings are not changed.
- **Copy text** puts the original text on the clipboard, acting tags included.
- **Export as MP3…** converts the cached audio to MP3 and asks where to save it. The suggested file name contains the date, time, tag and model. The item is greyed out when the audio is no longer cached (only the newest 50 are kept); replay the row once to create it again.

In the Model column, "(requested)" marks a model the sender asked for in the message, and "(regenerated)" a row made by replaying with another model or voice.

In the Text column, a message that came with a `title` shows it first, as `«title» text`, so you can scan the list by heading without opening rows. The box under the history shows the selected row in full: its title, the sender's name (`from`), the text, and `meta` as formatted JSON.

#### Editing a history row

The history is a log you can correct and pick up from later. A message that came in as chat may turn out to be a question: retag it, fix the wording, and have it spoken.

- Select a row and press **Edit…** beside the box under the history, or right-click the row and choose **Edit…**. Double-click still replays.
- You can change the **Tag** (one of the registered tags), the **Title** (add one to a row that has none, or empty the field to remove it) and the **Text**.
- **Save** only saves. **Save and speak** saves and then speaks that one row once, right away, whatever the tag filter, the speech switch and the row's status are. It does not change the filter: later messages with that tag are still filtered as before.
- **The original is kept.** The first time a row is edited, the app stores its original text and tag (`original_text` and `original_category` in `history.json`) and never overwrites them on later edits. The row is marked "· edited" in the Status column, and the box under the history shows when it was edited and the original text and tag below the current text.
- **The edited text is what is spoken** from then on, by Replay, Speak now and Replay with another model or voice. When the text changes, the cached audio for the row is discarded, so the old audio is never played for the new text; the next play generates it again. Changing only the tag or the title keeps the audio.
- A row that is being generated or played at that moment cannot be saved; save again when it has finished.

The Voice column shows the name from the [voice list](#the-voice-list), or the start of the voice ID (`0a1b2c3d…`) if the voice has no name. If two voices have the same name, the start of the ID follows the name. "Default" means no voice was specified, so Fish Audio used its default voice. "—" means no audio was generated, or the row was saved before the app recorded voices. For speech made by Irodori-TTS it shows the name of the reference audio file.

The Gen. time column shows how long it took from receiving the message until its audio was ready. It includes time spent in the queue, so a message that waited for an earlier one to finish playing (or that was held while speech was off) shows a longer time. To compare models, look at messages that did not have to wait, or at the `tts generated … in N s` lines in `logs/app.log`, which time only the request to Fish Audio.

| Shown | Meaning |
|---|---|
| `2.34s` | Audio was generated, 2.34 seconds after the message was received. If the status is Failed and no audio could be made, this is the time until it failed |
| `2.34s → cache` | Generated in 2.34 seconds; the last replay used the cached audio instead of generating it again |
| `Cache` | Replayed from cached audio, and the time it originally took was not recorded (rows from before 0.10.0) |
| `—` | No audio was generated (filtered out, discarded, nothing to read, commands), or the row is from before 0.10.0 |

For the queue folder the time starts when the file was written; for the shared folder, when the app picked the file up, so the sync delay is not included; for replays and text written in the app, when you pressed the button.

### All controls

Rest the mouse on a control for about half a second and a short explanation appears: what the control does and what side effects it has. The explanations follow the language of the window. They are also on the column headings of the history, and in the tag editor and the writing window.

| Control | What it does |
|---|---|
| Status, Queue | Idle / Generating / Playing, and how many messages are waiting |
| Speech on | Speech on/off |
| Hold messages while off | Keep messages that arrive while speech is off, instead of discarding them |
| Language | Switch the window between English and Japanese |
| Tag filter | A preset drop-down and one checkbox per tag |
| Edit tags… | Tag editor: Add, Rename, Delete, ↑ ↓ to reorder |
| Voice: Model, Voice (reference_id), Apply, Reset to defaults | Model and voice used from the next message on |
| Voice list… | Name the voices used so far, or remove them from the list |
| Irodori-TTS: State, Keep loaded, Release, Irodori-TTS folder, Reference audio | [Local speech](#irodori-tts-speech-made-on-this-pc-optional): whether a model is in VRAM now, how long it stays after its last use (default 10 min), unload it now, where Irodori-TTS is installed, and the audio file that gives it its voice. On macOS the two fields are **irodori-cpu program** and **Voice file**, and it is memory rather than VRAM |
| Shared folder: Watch, Choose folder…, Check every N s | Read JSON files dropped into a synced folder; which folder; how often to look (1 to 60 seconds). The words after the second checkbox show the state: Off / Choose a folder / Cannot open the folder / Watching |
| Delete message files older than 1 hour from the folder | Tidy the shared folder. Untick to leave every file in place |
| Allow commands from the shared folder | Also run [command](#commands-speech-onoff-tags-volume-stop-clear-queue) files dropped into the shared folder. Off by default: with it on, anyone who can write to the folder can unmute this PC |
| Volume | Also applies to audio that is already playing |
| Stop | Stop the message being generated or played |
| Clear queue | Discard everything that is waiting |
| Write and speak… | Open the window for writing text and speaking it on the spot |
| Replay selected | Replay the selected history row (double-click does the same) |
| Replay selected with another model or voice | Reuses cached audio for the same text, voice and model; otherwise generates it and adds a row marked "(regenerated)" |
| History columns | Time, Tag, Route (WebSocket / HTTP / Folder (SSH) / Shared folder / In app), Sender IP, Model actually used, Voice actually used, Gen. time (from receiving the message to finished audio), Status ("· edited" is added for an edited row), Text (the text, with the sender's `title` in front when there is one) |
| Box under the history | Full text of the selected row, with the sender's title, name (`from`) and `meta`; for an edited row, also the original text and tag |
| Edit… (beside the box) | Edit the tag, title and text of the selected row. See [Editing a history row](#editing-a-history-row) |
| Right-click menu | Replay, Speak now, Replay with another model or voice, Edit…, Copy text, Export as MP3… |
| Server: listening on :8765, connections N | The server is listening on that port, with N WebSocket connections |
| Copy token | Copy the shared token to the clipboard |

Status values in the history: Waiting, Generating, Playing, Played, Stopped, Failed, Filtered out, Discarded (speech off), Nothing to read. Rows for [commands](#commands-speech-onoff-tags-volume-stop-clear-queue) say **Command** in the Tag column and have the status Done, Refused (not allowed) or Refused (no reply here).

## Writing text in the app

Press **Write and speak…** to open a small window where you can type any text and have it generated and played on the spot. It is handy for trying a voice or hearing what a tag does.

![The writing window: a text box, buttons that insert acting tags, buttons that wrap the selection, and tag and model drop-downs](docs/images/compose-en.png)

- The text box takes several lines. Choose a tag and a model (pick from the drop-down or type a name), then press **Generate and play**, or Ctrl+Enter.
- The **Acting tags** buttons insert a bracket tag such as `[cheerfully]` at the cursor. The buttons differ by language (`[明るく]` and so on in Japanese), because the tag is part of the text that is read. The **Wrap** buttons wrap the selected text in a pair such as `<soft>...</soft>`; with nothing selected they insert an empty pair and put the cursor inside. Change the buttons by editing `ACTING_TAGS` in `i18n.py` and `WRAP_TAGS` in `yomiage_tagvoice.py`.
- Because you pressed the button yourself, the text is spoken even when speech is off or the tag is filtered out.
- The result is kept in the history and the cache like any other message. Its route is shown as "In app", and you can replay it, replay it with another model or voice, or export it as MP3.
- A model different from the one in the settings applies to that one message only. The voice is the one in the settings.

## Settings

`settings.json` is written by the app; [`settings.example.json`](settings.example.json) shows every key with its default. You can edit the file while the app is running: it is re-read within about half a second and the window follows. Only the `ws_*` keys need a restart.

| Key | Meaning |
|---|---|
| `enabled`, `keep_when_off` | Speech on/off, and whether to keep messages while off |
| `category_labels`, `categories` | Tags (key to display name) and which are spoken |
| `volume` | 0 to 100 |
| `language` | Language of the window: `"en"` (default) or `"ja"` |
| `tts_model`, `tts_reference_id` | Default model and voice |
| `voice_list` | The [voice list](#the-voice-list): `[{"name": "...", "id": "..."}]` |
| `export_dir` | Folder last used for MP3 export |
| `ws_enabled`, `ws_host`, `ws_port` | Whether to run the HTTP/WebSocket server, and where it listens |
| `ws_token` | Shared token. Generated on first start. Set it to `""` and restart to get a new one |
| `shared_enabled`, `shared_dir` | Whether to watch a shared folder, and which folder (off and empty by default) |
| `shared_interval` | Seconds between looks at the shared folder, 1 to 60 (default 3) |
| `shared_cleanup` | Delete message files from the shared folder one hour after they were written (default `true`) |
| `shared_commands` | Run command files dropped into the shared folder (default `false`). Commands over HTTP and WebSocket do not depend on this |
| `irodori_dir` | Folder where [Irodori-TTS](#irodori-tts-speech-made-on-this-pc-optional) is installed (the one that holds `.venv`). Empty by default: not set up |
| `irodori_ref_wav` | Reference audio file for the Irodori-TTS voice. Empty by default: the model picks a voice. On macOS: an irodori-cpu voice file (`.voice.gguf`) or a WAVE recording |
| `irodori_cpu_bin` | macOS only: the [irodori-cpu](#on-macos-irodori-cpu) program. Empty by default: looked for in `PATH` and `~/.local/bin` |
| `irodori_keep_min` | Minutes an Irodori-TTS model stays in VRAM (on macOS: in memory) after its last generation (default `10`). `0`: do not keep it, `-1`: keep it always. Other numbers of minutes work too |

The last 200 history entries are kept in `history.json`; audio for the most recent 50 is kept in `cache\`. The ids of messages taken from the shared folder are kept in `shared_seen.json` for 7 days.

## Start at logon

On Windows (for a Mac, see [macOS](#macos)):

```powershell
powershell -ExecutionPolicy Bypass -File .\install_task.ps1
```

This registers a Task Scheduler task named `YomiageTagvoice` that starts the app minimized when you log on. A second copy of the app exits immediately, so starting it twice is harmless. Closing the window quits the app; minimize it to keep it running.

### After updating from 0.11.2 or earlier

Until version 0.11.2 the main program was `app.py`. Since version 0.12.0 it is `yomiage_tagvoice.py`, and `app.py` no longer exists. A Task Scheduler task or LaunchAgent registered with an older version still points at `app.py`, so after updating **the app no longer starts at logon until you register it again**. Do this once. `settings.json` (including the token), `fish.env` and the history are not touched, and senders need no change.

Windows:

```powershell
cd C:\path\to\yomiage-tagvoice
git pull
# close the app window if it is open, then:
powershell -ExecutionPolicy Bypass -File .\install_task.ps1    # replaces the old task
Start-ScheduledTask -TaskName YomiageTagvoice
```

macOS:

```sh
cd /path/to/yomiage-tagvoice
git pull
sh install_launchagent.sh        # rewrites the plist and restarts the app
```

If you never registered the app to start at logon, there is nothing to re-register: start it with `yomiage_tagvoice.py` instead of `app.py`. Change any shortcut or script of your own that starts `app.py` in the same way.

## Using it from an AI agent

Any agent that can run a shell command or make an HTTP request can use this app: Claude Code, Codex, Antigravity, Cursor, Gemini CLI, Muse, or a script of your own.

- [AGENTS.md](AGENTS.md) is the entry point for agents. It says what the app is, what an agent must and must not do, and gives the exact request to POST.
- [docs/AGENT_GUIDE.md](docs/AGENT_GUIDE.md) is the step-by-step setup: where to put `speak.py`, how to store the token, and a block of instructions to paste into the agent's instruction file. The same block works in `CLAUDE.md`, `AGENTS.md`, `GEMINI.md`, a Cursor rules file or a system prompt.

The quickest way to set it up is to give your agent this repository's address and ask it to connect itself.

## Security

Read this before you let another machine send to the app.

- **By default the server listens on `127.0.0.1` only**, so nothing outside this PC can reach it. To accept messages from another machine, set `ws_host` in `settings.json` to the address of a private network interface (for example your VPN or Tailscale address), or to `0.0.0.0` for all interfaces, and restart.
- **`0.0.0.0` exposes the port to your whole LAN**, and to anything else that can route to the PC. Prefer binding to a VPN address. Do not forward the port from your router, and do not put it on the public internet.
- **Traffic is not encrypted** (`http://` and `ws://`). The token and every message travel in clear text. Use it on the same machine, or inside an encrypted tunnel such as WireGuard, Tailscale or SSH port forwarding.
- **The token is the only protection.** Anyone who has it can make your PC speak arbitrary text and spend your Fish Audio credits. Keep it out of chat logs, screenshots and repositories. If it leaks, set `ws_token` to `""` and restart to generate a new one.
- **Send the token in the `Authorization` header.** `?token=` in the address also works, but addresses tend to end up in shell history and proxy logs.
- **Anyone who can write to the shared folder can make this PC speak**, and spend your Fish Audio credits, if you turn on the [shared folder](#4-shared-folder-google-drive-and-the-like) route. There is no token on that route: access to the folder is the only protection. Share the folder with as few accounts as possible, give write access only to the sender, and switch **Watch** off when you do not use it. Messages also sit in the sync service's cloud until they are deleted.
- **[Commands](#commands-speech-onoff-tags-volume-stop-clear-queue) can switch speech and tags on or off, change the volume, stop playback and empty the queue, and nothing else.** Anyone with the token can send them over HTTP or WebSocket. Through the shared folder they are refused unless you tick **Allow commands from the shared folder**; leave it unticked unless you trust everyone who can write to that folder, because a command can unmute a PC you muted on purpose. Every command that ran, and every one refused for lack of that permission, is listed in the history.
- **`settings.json` and `fish.env` hold secrets** and `history.json`, `shared_seen.json`, `queue\`, `done\`, `cache\` and `logs\` hold everything that was said. They are in `.gitignore`; keep it that way.
- **Message text is sent to Fish Audio**, a third party. Do not send anything you would not send to them. Messages made with an `irodori` model are generated on this PC and are not sent.
- Windows may ask whether to allow Python through the firewall the first time the app listens on a non-local address. Allow it only on private networks.

## Files

| File | Role |
|---|---|
| `yomiage_tagvoice.py` | Window, tag editor, writing window, single-instance check |
| `i18n.py` | Every string shown in the window, in English and Japanese |
| `tooltip.py` | The explanations shown when the mouse rests on a control |
| `engine.py` | Queue, Fish Audio request, playback, settings, history |
| `irodori.py` | Irodori-TTS: starting, keeping and releasing the model process; acting tags to style caption |
| `irodori_worker.py` | The model process itself. Run by the Python of Irodori-TTS, not by the app's |
| `irodori_cpu.py` | Irodori on macOS: starting, keeping and releasing `irodori-cpu serve`, and sending text to its API |
| `ws_server.py` | HTTP and WebSocket server (aiohttp) |
| `shared_folder.py` | Watches the shared folder and passes new message files to the queue |
| `commands.py` | The list of commands and the checks on a command message |
| `recv_text.py` | Puts JSON from standard input into `queue\` |
| `client/speak.py` | Sender command, standard library only |
| `install_task.ps1` | Windows: registers the logon task |
| `install_launchagent.sh` | macOS: registers the LaunchAgent (tried on a real Mac: it registers and starts the app; the start after logging in again was not checked, see [macOS](#macos)) |
| `settings.example.json`, `fish.env.example` | Samples; the real files are created locally and not committed |
| `AGENTS.md` | Entry point for AI agents, with the message format |
| `CHANGELOG.md`, `CHANGELOG.ja.md` | What changed in each version, in English and Japanese |
| `docs/` | Setup guide for AI agents, the [model comparison](docs/MODELS.md), and the screenshots used on this page |
| `tests/` | Unit tests |

Playback converts the audio to WAV with ffmpeg. On Windows it is played through the MCI API, which is what allows volume changes and stopping in the middle of a message. On macOS it is played by `afplay`.

## Tests

```powershell
.venv\Scripts\python -m unittest discover tests -v
```

The tests replace Fish Audio and the audio player with fakes: they make no sound, call no API and need no key. The server and client tests listen on a free port on `127.0.0.1`. The MP3 tests need ffmpeg and are skipped without it. The Irodori-TTS tests use a fake model process and need neither Irodori-TTS nor a GPU.

## Limitations

- Windows and macOS only. Linux is not supported: there is no playback code for it.
- On macOS the volume cannot be changed in the middle of a message.
- Two ways to make speech: Fish Audio, and Irodori on this PC. Irodori runs through Irodori-TTS with a CUDA GPU on Windows, and through irodori-cpu on macOS. The Windows route was verified on a real PC. irodori-cpu on macOS was also checked on a real Mac: generating, keeping the model loaded, switching models and the automatic release. What was not checked there (how the window looks, listening by ear, the resident size display and more) is listed under [On macOS: irodori-cpu](#on-macos-irodori-cpu). With neither installed, a message for an `irodori` model fails on its own with the reason shown, and the app and Fish Audio keep working as usual.
- With Irodori-TTS, an acting tag applies to the whole message, not to the place where it stands, and sound tags such as a sigh become part of the reading style instead of a sound.

## License

No license is granted. All rights reserved. You may read the code, but this repository does not give you permission to copy, modify or redistribute it.
