"""Irodori-TTS の推論プロセス。アプリ（irodori.py）が、Irodori-TTS 側の Python で起動する。

    <Irodori-TTS>/.venv/…/python -I -X utf8 -u irodori_worker.py --repo <Irodori-TTS>
        --checkpoint <Hugging Face のリポジトリ名> --pdd-steps <0 | 2 | 4>
        --precision <fp32 | bf16> --parent-pid <アプリの PID>

起動するとモデルを1つ読み込み、標準入力から1行ずつ届く JSON の依頼を順に合成する。
返事は標準出力に JSON を1行ずつ。ライブラリの出力は標準エラー（アプリが logs/ に書く）に回す。

    起動直後: {"event": "started", "pid": 本体の PID}
    ロード後: {"event": "ready", "load_sec": 13.92, "vram_bytes": 3435973836}   か   {"event": "error", "error": "..."}
    依頼:    {"id": 1, "texts": ["文1", "文2"], "caption": "…", "ref_wav": "…", "out": "….wav"}
    返事:    {"id": 1, "ok": true, "gen_sec": 0.29, "audio_sec": 4.2, "vram_bytes": 3435973836}
             か   {"id": 1, "ok": false, "error": "..."}

vram_bytes は、このプロセスの PyTorch が GPU に確保しているメモリ（torch.cuda.memory_reserved）。
分からなければ null。

標準入力が閉じたら（アプリが解放した）終わる。アプリのプロセスがいなくなったときは、
ロードや合成の途中でもすぐ終わる。
このファイルは標準ライブラリと Irodori-TTS だけに頼る（アプリのほかの部品は読み込まない）。
"""
import argparse
import json
import math
import os
import sys
import threading
import time
import traceback

# 文と文の間に入れる無音（秒）
GAP_SEC = 0.25


def patch_pdd(steps):
    """DeNA の蒸留版（PDD）用の差し替え。モデルカードのコードのとおり、出力層をステップ数分に
    広げ、サンプラーを PDD 用のものにする。"""
    import irodori_tts.checkpoint
    import irodori_tts.generation
    import torch

    class PDDModel(irodori_tts.checkpoint.TextToLatentRFDiT):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            out = self.out_proj
            self.out_proj = torch.nn.Linear(out.in_features, steps * out.out_features)

    def pdd_schedule(n):
        grid = torch.cos(torch.arange(129, dtype=torch.float64) * math.pi / 256)
        grid[0], grid[-1] = 1.0, 0.0
        return grid.float()[:: 128 // n]

    @torch.inference_mode()
    def sample_pdd(model, conditions, latent_mask, *, initial_noise, use_context_kv_cache=True, **_):
        x = initial_noise.float()
        context = model.project_context(conditions) if use_context_kv_cache else None
        times = pdd_schedule(steps).to(x.device)
        for i in range(steps):
            t = times[i].expand(x.shape[0]).to(model.dtype)
            out = model.velocity(x.to(model.dtype), t, conditions, latent_mask, context_kv=context)
            velocity = out.reshape(*x.shape[:2], steps, x.shape[2])[:, :, i].float()
            x = x + (times[i + 1] - times[i]) * velocity
        return x.to(model.dtype)

    irodori_tts.checkpoint.TextToLatentRFDiT = PDDModel
    irodori_tts.generation.sample_euler_rf_cfg = sample_pdd


def watch_parent(pid):
    """アプリ（親プロセス）がいなくなったら、ロードや合成の途中でもすぐ終わって VRAM を空ける。"""
    if not pid:
        return

    def wait():
        if sys.platform == "win32":
            import ctypes

            kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
            kernel32.OpenProcess.restype = ctypes.c_void_p
            kernel32.WaitForSingleObject.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
            handle = kernel32.OpenProcess(0x00100000, False, pid)  # SYNCHRONIZE
            if handle:
                kernel32.WaitForSingleObject(handle, 0xFFFFFFFF)
        else:
            while os.getppid() == pid:
                time.sleep(1)
        os._exit(0)

    threading.Thread(target=wait, daemon=True).start()


def load(checkpoint, pdd_steps, precision):
    if pdd_steps:
        patch_pdd(pdd_steps)
    from irodori_tts.inference_runtime import InferenceRuntime, RuntimeKey, download_hf_checkpoint

    path = download_hf_checkpoint(checkpoint)
    return InferenceRuntime.from_key(RuntimeKey(
        checkpoint=path, model_device="cuda", codec_device="cuda",
        model_precision=precision, codec_precision=precision))


def vram_bytes():
    """このプロセスの PyTorch が GPU に確保しているメモリ（バイト）。分からなければ None。

    モデルの重みと、PyTorch が使い回すために手放さずにいる分を含む。CUDA 自体が使う分（数百 MiB）は
    含まないので、nvidia-smi で見える増え方よりは少ない。
    """
    try:
        import torch

        value = int(torch.cuda.memory_reserved())
    except Exception:
        return None
    return value if value > 0 else None


def synthesize(tts, request):
    """依頼の文を順に合成し、間に短い無音を挟んでつなげて、wav に保存する。音声の秒数を返す。"""
    import torch
    from irodori_tts.inference_runtime import SamplingRequest, save_wav

    audios, rate = [], None
    for text in request["texts"]:
        result = tts.synthesize(SamplingRequest(
            text=text,
            ref_wav=request.get("ref_wav") or None,
            style_caption=request.get("caption") or None,
        ))
        if audios:
            audios.append(torch.zeros(1, int(GAP_SEC * result.sample_rate)))
        audios.append(result.audio.detach().to(device="cpu", dtype=torch.float32))
        rate = result.sample_rate
    if not audios:
        raise ValueError("no text")
    audio = torch.cat(audios, dim=1)
    save_wav(request["out"], audio, rate)
    return audio.shape[1] / rate


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--repo", required=True)
    parser.add_argument("--checkpoint", required=True)
    parser.add_argument("--pdd-steps", type=int, default=0)
    parser.add_argument("--precision", default="fp32", choices=["fp32", "bf16"])
    parser.add_argument("--parent-pid", type=int, default=0)
    args = parser.parse_args()

    # 返事の通り道を確保してから、ふつうの出力（print やライブラリの進み具合）は標準エラーに回す
    replies = os.fdopen(os.dup(1), "w", encoding="utf-8", newline="\n")
    os.dup2(2, 1)
    sys.stdout = sys.stderr

    def send(message):
        replies.write(json.dumps(message) + "\n")
        replies.flush()

    # 本体の PID を最初に知らせる。仮想環境の python.exe は本体を子として起こすだけの入り口なので、
    # アプリは、この PID のプロセスが消えたのを確かめてから次のモデルを載せる
    send({"event": "started", "pid": os.getpid()})
    watch_parent(args.parent_pid)

    os.chdir(args.repo)
    sys.path.insert(0, args.repo)
    t0 = time.time()
    try:
        tts = load(args.checkpoint, args.pdd_steps, args.precision)
    except BaseException as e:
        traceback.print_exc()
        send({"event": "error", "error": f"{type(e).__name__}: {e}"[:500]})
        return 1
    send({"event": "ready", "load_sec": round(time.time() - t0, 2), "vram_bytes": vram_bytes()})

    # 依頼を読むのは、この本線だけ。Windows では、別スレッドが標準入力を読んで待っている間、
    # ライブラリの読み込みが止まってしまうため（標準のハンドルに触る処理が待たされる）。
    for line in sys.stdin:
        request = None
        try:
            request = json.loads(line)
            t0 = time.time()
            audio_sec = synthesize(tts, request)
            send({"id": request["id"], "ok": True, "gen_sec": round(time.time() - t0, 2),
                  "audio_sec": round(audio_sec, 2), "vram_bytes": vram_bytes()})
        except Exception as e:
            traceback.print_exc()
            send({"id": request.get("id") if isinstance(request, dict) else None, "ok": False,
                  "error": f"{type(e).__name__}: {e}"[:500]})
    return 0  # 標準入力が閉じた: アプリが解放した


if __name__ == "__main__":
    sys.exit(main())
