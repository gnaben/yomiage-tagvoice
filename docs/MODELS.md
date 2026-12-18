# Model comparison

日本語版: [MODELS.ja.md](MODELS.ja.md)

Every model name that yomiage-tagvoice handles, side by side: the Fish Audio models (made in the cloud) and the Irodori-TTS models (made on this PC). How to set either up is in the [README](../README.md).

## Which one to use

| If you want… | Use | Why |
|---|---|---|
| To play games on the same GPU while it speaks | `irodori-mf-int8`, kept loaded | About 3.20 GiB of VRAM instead of 5 to 6, and 0.38 s per line |
| The best quality from Irodori-TTS | `irodori` | The original model with the full 40 steps. Slowest: 1.14 s per line |
| The fastest answer | `irodori-pdd2`, or `irodori-pdd4` | 0.30 s and 0.36 s per line, once loaded. They need 5 to 6 GiB of VRAM |
| Low VRAM without a third-party checkpoint | `irodori-int8` | The official int8 release: 3.20 GiB, but 40 steps, so 1.38 s per line |
| No GPU, no setup, or English and other languages | Fish Audio (`drama-3`, `s3-pro-free`, …) | Nothing runs on this PC. Needs a network connection and an API key; paid models are billed |

Rules that hold for all Irodori-TTS models:

- **Only one model is in VRAM at any time.** A message for another Irodori-TTS model unloads the current one first; the new one is loaded only after the old model's process is confirmed gone. Switching therefore costs a full load (12.05 to 17.33 seconds) each time, so choose one model for everyday use rather than mixing them message by message.
- **Nothing is loaded at startup.** The first Irodori-TTS message loads the model, and takes that much longer.
- **Keep loaded** (in the Irodori-TTS section of the window; `irodori_keep_min` in `settings.json`) sets how long the model stays in VRAM after its last generation: Don't keep / 5 / 10 / 30 / 60 minutes / Always. The default is 10 minutes. "Don't keep" frees the VRAM after every message, and every message then pays the load time.
- **Release** unloads the model at once, for example just before starting a game. The next Irodori-TTS message loads it again.
- Fish Audio models use no VRAM and are not affected by any of this.

## Irodori-TTS models (made on this PC)

| Model name | Method | Resident VRAM | First load | Generation | Quality tendency | Emotion / style caption | Source | Suited to |
|---|---|---|---|---|---|---|---|---|
| `irodori` | Original model, 40 steps, BF16 | 5.79 GiB | 17.01 s | 1.14 s | Expected to be the best of the five (full sampling, full precision) | Expected to follow the caption most closely: the caption is applied as guidance at every step | Official ([Aratako/Irodori-TTS-v5-Small](https://huggingface.co/Aratako/Irodori-TTS-v5-Small)) | Quality first; lines where the feeling matters |
| `irodori-pdd4` | Distilled (PDD), 4 steps, BF16 | 5.79 GiB | 16.83 s | 0.36 s | Expected to be close to the original, with some loss from distillation | Takes the caption. How strongly it follows was not evaluated | DeNA ([dena-ai/Irodori-TTS-v5-Small-PDD-4step](https://huggingface.co/dena-ai/Irodori-TTS-v5-Small-PDD-4step)), not by the Irodori-TTS author | Fast answers with VRAM to spare |
| `irodori-pdd2` | Distilled (PDD), 2 steps, BF16 | 5.21 GiB | 17.33 s | 0.30 s | Expected to be a little below `irodori-pdd4` (fewer steps) | Takes the caption. How strongly it follows was not evaluated | DeNA ([dena-ai/Irodori-TTS-v5-Small-PDD-2step](https://huggingface.co/dena-ai/Irodori-TTS-v5-Small-PDD-2step)), not by the Irodori-TTS author | The fastest answers |
| `irodori-int8` | Original model, 40 steps, int8 weights (other layers BF16) | 3.20 GiB | 13.81 s | 1.38 s | Expected to be close to `irodori`, with some loss from quantization | Same mechanism as `irodori` | Official ([Aratako/Irodori-TTS-v5-Small-Quantized](https://huggingface.co/Aratako/Irodori-TTS-v5-Small-Quantized), `int8-weight-only`) | Low VRAM when speed does not matter |
| `irodori-mf-int8` | MeanFlow, 4 steps, int8 weights (other layers BF16) | 3.20 GiB | 12.05 s | 0.38 s | Expected to be below the original: distilled and quantized | Takes the caption, but its guidance is fixed in the weights, so the effect may be weaker. Not evaluated | **Third party** ([awepo/Irodori-TTS-v5-Small-MF-Quantized](https://huggingface.co/awepo/Irodori-TTS-v5-Small-MF-Quantized), `int8-weight-only`, MIT license). Not published by the Irodori-TTS author | Everyday use next to a game: low VRAM and fast |

### Measurement environment

The numbers in the table above were measured on this one PC on 2026-12-19. The versions were read on that PC the same day.

| Item | Value |
|---|---|
| GPU | NVIDIA GeForce RTX 4070 Ti SUPER, 16 GB of VRAM (`nvidia-smi` reports 16376 MiB), driver 621.14 |
| OS | Windows 11 Pro 26H2 (build 26300.10251), 64-bit |
| CPU | AMD Ryzen 7 9800X3D (8 cores, 16 threads) |
| Memory | 32 GB (DDR5-5600, 2 × 16 GB) |
| Python | 3.12.8 (the one in the Irodori-TTS virtual environment) |
| PyTorch | 2.10.0+cu128 (CUDA 12.8, cuDNN 9.10.2) |
| Libraries in the same environment | torchaudio 2.10.0+cu128, torchao 0.16.0, transformers 5.12.1, peft 0.20.0, safetensors 0.7.0, dacvae 1.0.0, numpy 2.3.5 |
| Irodori-TTS | [Aratako/Irodori-TTS](https://github.com/Aratako/Irodori-TTS) at commit `aeff593` |
| App | yomiage-tagvoice 0.11.0 as shipped: every Irodori-TTS model runs with BF16 for the model and the codec, on CUDA |

The conditions in short:

- The line is one 45-character Japanese sentence that becomes 8.76 seconds of audio.
- Generation is the median of five generations with the model already loaded.
- VRAM in use before each load (the baseline) was about 2.60 GiB.
- First load includes starting Python and importing PyTorch.
- The first measurement ran while the app's own Irodori-TTS process was still in VRAM and competed with it, so it was discarded. The numbers in the table are from a second run, made after that model was released.
- Numbers are given to two decimal places.

### How the numbers were measured

- **Clean state**: the app's own Irodori-TTS model was released before measuring and stayed unloaded throughout (checked before and after). The first results, taken before it was released, competed with it and are not used. No other Python process was using the GPU. VRAM in use before each load was about 2.60 GiB (desktop and other programs). The models were measured one after another, never two at once.
- **Line**: one 45-character Japanese sentence that becomes 8.76 seconds of audio, with a reference audio file and the plain style caption.
- **Resident VRAM**: the rise in the GPU's total memory in use (`nvidia-smi`) from before the load to after the first generation. It includes the codec, the text and caption encoders and PyTorch's cache. It moved by up to about 0.60 GiB between runs of the same model (`irodori-pdd4` read 5.62, 5.79 and 6.38 GiB; `irodori-pdd2` 5.21 and 5.79 GiB), so treat a difference of that size as noise. Much longer text needs somewhat more.
- **First load**: from starting the model's process to the model being ready, including starting Python and importing PyTorch, with the model files already downloaded. The first use of each model also downloads it from Hugging Face.
- **Generation**: the median of five generations of the line with the model already loaded, as timed by the app (sending the request to the model's process, synthesis, and writing the wav file). The very first generation after a load takes about 1 second longer. The Gen. time column of the history is longer still: it also counts waiting in the queue, the load if there was one, and converting the audio.
- **Quality and emotion columns are expectations, not measurements.** They follow from how each model is made (number of steps, distillation, quantization). Nobody compared the audio by ear for this table: listen for yourself before settling on one.
- Not offered, so not measured: the MeanFlow model without quantization (Aratako/Irodori-TTS-v5-Small-MF). As an estimate only, it should need about as much VRAM as the other BF16 models (5 to 6 GiB) at about the speed of `irodori-mf-int8`.

## Fish Audio models (made in the cloud)

| Model name | Method | Resident VRAM | First load | Generation | Quality tendency | Emotion / acting tags | Source | Suited to |
|---|---|---|---|---|---|---|---|---|
| `drama-3` | Cloud API | None | None | 1.15 s (median of 58 messages) | Not evaluated here | Follows acting tags such as `[cheerfully]`, placed where they should take effect | Fish Audio (official service, paid) | Lines with emotion tags |
| `s3-pro` | Cloud API | None | None | Not measured (2 messages only) | Not evaluated here | Depends on the model; see Fish Audio's documentation | Fish Audio (official service, paid) | General use |
| `s2.1-pro` | Cloud API | None | None | Not measured (2 messages only) | Not evaluated here | Depends on the model; see Fish Audio's documentation | Fish Audio (official service, paid) | General use |
| `s3-pro-free` | Cloud API | None | None | 2.30 s (median of 655 messages) | Not evaluated here | Depends on the model; see Fish Audio's documentation | Fish Audio (official service, free tier) | Everyday use at no cost |
| `s2.1-pro-free` | Cloud API | None | None | Not measured (2 messages only) | Not evaluated here | Depends on the model; see Fish Audio's documentation | Fish Audio (official service, free tier) | Everyday use at no cost |

- The generation times are **not comparable with the Irodori-TTS table**: they are the medians of the requests this one installation happened to send between 2026-12-12 and 2026-12-19 (messages of all lengths, over its own network connection), not timings of the 8.76-second line. The middle 80% of requests took 0.50 to 2.50 s for `drama-3` and 1.00 to 5.44 s for `s3-pro-free`. Your times depend on your network and on Fish Audio's load.
- Model names, prices and what each model can do are decided by Fish Audio and change; check the [Fish Audio documentation](https://docs.fish.audio/). Any other model name typed into the Model field is sent to Fish Audio as it is.
- With Fish Audio the voice is a `reference_id` and acting tags are passed through untouched. With Irodori-TTS the voice is a reference audio file and the tags become one style caption for the whole message ([details](../README.md#voice-and-acting-tags-with-irodori-tts)).
- Message text is sent to Fish Audio. With an Irodori-TTS model it stays on this PC.
