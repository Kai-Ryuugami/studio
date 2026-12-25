"""Run Wan in two GPU stages so the text model never overlaps the video model."""

import gc
import json
import sys
from pathlib import Path

import torch

import render


@torch.inference_mode()
def encode(path, texts, device, dtype):
    from diffusers import WanVACEPipeline
    from transformers import AutoTokenizer, UMT5EncoderModel

    render.report("Encoding scene directions")
    encoder = UMT5EncoderModel.from_pretrained(
        path,
        subfolder="text_encoder",
        dtype=dtype,
        device_map={"": str(device)},
        local_files_only=True,
    )
    tokenizer = AutoTokenizer.from_pretrained(
        path, subfolder="tokenizer", local_files_only=True
    )
    pipe = WanVACEPipeline(
        tokenizer=tokenizer, text_encoder=encoder, vae=None, scheduler=None
    )
    cache = {}
    for text in dict.fromkeys([render.NEGATIVE, *texts]):
        embedding, _ = pipe.encode_prompt(
            prompt=text,
            do_classifier_free_guidance=False,
            max_sequence_length=512,
            device=device,
        )
        if not torch.isfinite(embedding).all():
            raise RuntimeError("Text encoding failed. Try a fresh GPU runtime.")
        cache[text] = embedding.cpu()
    return cache


def staged(path, texts, device, dtype):
    from diffusers import (
        AutoencoderKLWan,
        UniPCMultistepScheduler,
        WanVACEPipeline,
        WanVACETransformer3DModel,
    )

    cache = encode(path, texts, device, dtype)
    gc.collect()
    if device.type == "cuda":
        torch.cuda.empty_cache()
    render.report("Loading Wan VACE 1.3B for animation")
    transformer = WanVACETransformer3DModel.from_pretrained(
        path,
        subfolder="transformer",
        torch_dtype=dtype,
        local_files_only=True,
        low_cpu_mem_usage=True,
    ).to(device)
    vae = AutoencoderKLWan.from_pretrained(
        path,
        subfolder="vae",
        torch_dtype=torch.float32,
        local_files_only=True,
    ).to(device)
    vae.enable_tiling()
    scheduler = UniPCMultistepScheduler.from_pretrained(
        path, subfolder="scheduler", flow_shift=3.0, local_files_only=True
    )
    pipe = WanVACEPipeline(
        tokenizer=None,
        text_encoder=None,
        vae=vae,
        scheduler=scheduler,
        transformer=transformer,
    )
    pipe.set_progress_bar_config(disable=True)

    def run(*, prompt, negative_prompt, **kwargs):
        return pipe(
            prompt_embeds=cache[prompt].to(device),
            negative_prompt_embeds=cache[negative_prompt].to(device),
            **kwargs,
        )

    return run


def main(folder):
    job = json.loads((folder / "job.json").read_text(encoding="utf-8"))
    if job["profile"] not in ("Draft", "Studio") or job["seconds"] not in (
        4,
        8,
        12,
        16,
        20,
        30,
        45,
        60,
        90,
        120,
    ):
        raise ValueError("Choose Draft or Studio and a supported duration.")
    if not torch.cuda.is_available():
        raise RuntimeError(
            "Select a GPU in Runtime → Change runtime type, then run again."
        )
    count = (job["seconds"] * render.FPS + render.CHUNK - 1) // render.CHUNK

    def load(size):
        dtype = (
            torch.bfloat16
            if torch.cuda.get_device_capability()[0] >= 8
            else torch.float16
        )
        return staged(
            render.model_path(size),
            render.prompts(job, count),
            torch.device("cuda:0"),
            dtype,
        )

    try:
        render.render(folder, job, load)
    except torch.cuda.OutOfMemoryError:
        sys.exit(
            "GPU memory exhausted. Start a fresh runtime and use Draft with one reference."
        )


if __name__ == "__main__":
    main(Path(sys.argv[1]))
