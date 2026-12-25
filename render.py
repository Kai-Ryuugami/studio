"""Local, resumable Wan VACE renderer. One process owns a take directory."""

import json
import os
import re
import subprocess
import sys
from pathlib import Path

os.environ["HF_HUB_DISABLE_TELEMETRY"] = "1"
os.environ["HF_HUB_DISABLE_IMPLICIT_TOKEN"] = "1"
os.environ["HF_HUB_DISABLE_PROGRESS_BARS"] = "1"

import imageio_ffmpeg
from PIL import Image, ImageOps

NEGATIVE = (
    "flicker, inconsistent costume, blurry faces, duplicate limbs, text, "
    "subtitles, static slideshow, distorted anatomy, split screen, character sheet"
)
FPS = 16
CHUNK = 4 * FPS
CONTEXT = 9
# width, height, denoising steps, checkpoint
PROFILES = {
    "Draft": (512, 288, 18, "1.3"),
    "Studio": (832, 480, 30, "1.3"),
    "Ultra": (1280, 720, 35, "14"),
}
REVISIONS = {
    "1.3": "ec4d2cb062b548996b179d493fdd05340de702a1",
    "14": "db79b90c60bbb45ceec9e41b9d5a4df934538ac4",
}
MOODS = {
    "Cinema": "Layered parallax, gentle tracking camera and luminous rim light.",
    "Action": "Dynamic low tracking angle, clear anticipation and weighted follow-through.",
    "Drama": "Slow push in, subtle changes of gaze and expression, soft bounced light.",
}


def report(message, **fields):
    print(json.dumps(dict(message=message, **fields)), flush=True)


def prompts(job, count):
    # Distribute ordered beats without skipping any or requiring a second model.
    scene = job["scene"].strip()
    lines = [line.strip() for line in scene.splitlines() if line.strip()]
    beats = lines if len(lines) > 1 else re.split(r"(?<=[.!?])\s+", scene)
    for i in range(count):
        start = i * len(beats) // count
        end = max(start + 1, (i + 1) * len(beats) // count)
        action = " ".join(beats[start:end])
        timing = (
            "Establish the setting and begin the movement."
            if not i
            else ("Continue the movement smoothly from the preceding frames.")
        )
        if i == count - 1:
            timing += " Resolve the action into a clear final pose."
        yield (
            f"Cinematic hand-drawn 2D Japanese anime. {action} {timing} "
            f"{MOODS[job['mood']]} Keep the same character, face, costume and palette "
            "as the reference art. Precise ink lines, crisp cel shading, painted backgrounds. "
            "Fluid articulated movement, hair and fabric respond to inertia."
        )


def model_path(size):
    from huggingface_hub import snapshot_download

    model = f"Wan-AI/Wan2.1-VACE-{size}B-diffusers"
    options = {
        "repo_id": model,
        "revision": REVISIONS[size],
        "allow_patterns": [
            "model_index.json",
            "scheduler/*",
            "tokenizer/*",
            "text_encoder/*",
            "transformer/*",
            "vae/*",
        ],
    }
    report(f"Checking local Wan {size}B weights")
    # A marker distinguishes a completed download from a partially cached snapshot.
    from huggingface_hub.constants import HF_HUB_CACHE

    marker = Path(HF_HUB_CACHE) / ("kairo-" + REVISIONS[size])
    if marker.is_file():
        path = snapshot_download(**options, local_files_only=True)
    else:
        report(
            f"Downloading Wan {size}B weights on first use (about {19 if size == '1.3' else 75} GB)"
        )
        path = snapshot_download(**options, max_workers=2)
        marker.touch()
    return path


def load_model(size):
    import torch
    from diffusers import AutoencoderKLWan, UniPCMultistepScheduler, WanVACEPipeline

    cuda = torch.cuda.is_available()
    if size == "14" and not cuda:
        raise ValueError("Ultra requires a CUDA GPU. Select Draft or Studio.")
    path = model_path(size)
    report("Loading model on " + ("CUDA" if cuda else "CPU • very slow"))
    dtype = (
        torch.bfloat16 if not cuda or torch.cuda.is_bf16_supported() else torch.float16
    )
    vae = AutoencoderKLWan.from_pretrained(
        path, subfolder="vae", torch_dtype=torch.float32
    )
    pipe = WanVACEPipeline.from_pretrained(
        path, vae=vae, torch_dtype=dtype, local_files_only=True
    )
    pipe.scheduler = UniPCMultistepScheduler.from_config(
        pipe.scheduler.config, flow_shift=5.0 if size == "14" else 3.0
    )
    pipe.set_progress_bar_config(disable=True)
    pipe.vae.enable_tiling()
    if cuda:
        if os.environ.get("KAIRO_LOW_VRAM") == "1":
            pipe.enable_sequential_cpu_offload()
        else:
            pipe.enable_model_cpu_offload()
    return pipe


def generate(pipe, refs, context, prompt, frames, profile, seed, progress):
    import torch

    width, height, steps, _ = profile
    size = (width, height)
    # Wan expects 4k+1 frames. Drop the extra last frame on the opening segment.
    total = frames + (len(context) or 1)
    conditions = {}
    if context:
        conditions["video"] = context + [Image.new("RGB", size, (128,) * 3)] * frames
        conditions["mask"] = [Image.new("L", size, 0)] * len(context) + [
            Image.new("L", size, 255)
        ] * frames

    def callback(_pipe, step, _time, _kwargs):
        progress(step + 1, steps)
        return {}

    result = pipe(
        prompt=prompt,
        reference_images=refs,
        **conditions,
        negative_prompt=NEGATIVE,
        num_frames=total,
        width=width,
        height=height,
        num_inference_steps=steps,
        guidance_scale=5.0,
        generator=torch.Generator().manual_seed(seed),
        callback_on_step_end=callback,
        output_type="pil",
    ).frames[0]
    if len(result) != total:
        raise RuntimeError("Unexpected video length from Wan")
    return result[len(context) : len(context) + frames]


def ffmpeg(*args, data=None):
    subprocess.run(
        [imageio_ffmpeg.get_ffmpeg_exe(), "-v", "error", "-y", *args],
        input=data,
        check=True,
    )


def render(root, job, loader=load_model):
    profile = PROFILES[job["profile"]]
    width, height, _, size = profile
    length = job["seconds"] * FPS
    count = (length + CHUNK - 1) // CHUNK
    refs = [Image.open(f).convert("RGB") for f in sorted(root.glob("ref*.jpg"))]
    context, parts, pipe = [], [], None
    if job.get("opening_frame"):
        # Feed the composition through the same fixed video mask as a continuation.
        context = [
            ImageOps.fit(refs[0], (width, height), method=Image.Resampling.LANCZOS)
        ]
    for i, prompt in enumerate(prompts(job, count)):
        frames = min(CHUNK, length - i * CHUNK)
        part = root / f"part{i}.mp4"
        parts.append(f"file '{part.name}'\n")
        tail = root / f"tail{i}.png"
        if part.exists() and tail.exists():
            with Image.open(tail) as strip:
                context = [
                    strip.crop((0, j * height, width, (j + 1) * height))
                    for j in range(CONTEXT)
                ]
            continue
        if pipe is None:
            pipe = loader(size)

        def progress(step, steps, i=i, frames=frames):
            report(
                f"Segment {i + 1}/{count} · step {step}/{steps}",
                percent=int(99 * (i * CHUNK + frames * step / steps) / length),
            )

        progress(0, profile[2])
        new = generate(
            pipe, refs, context, prompt, frames, profile, job["seed"] + i, progress
        )
        if i == 0 and job.get("opening_frame"):
            new = context + new[:-1]
        context = new[-CONTEXT:]
        strip = Image.new("RGB", (width, height * CONTEXT))
        for j, frame in enumerate(context):
            strip.paste(frame, (0, height * j))
        strip.save(tail)
        # Commit the MP4 last. An incomplete segment is regenerated on resume.
        temp = root / "encoding.mp4"
        export = "1920:1080" if job["resolution"] == "1080p" else "1280:720"
        ffmpeg(
            "-f",
            "rawvideo",
            "-pix_fmt",
            "rgb24",
            "-s",
            f"{width}x{height}",
            "-r",
            str(FPS),
            "-i",
            "-",
            "-vf",
            f"scale={export}:force_original_aspect_ratio=increase:flags=lanczos,crop={export},setsar=1",
            "-c:v",
            "libx264",
            "-crf",
            "16",
            "-pix_fmt",
            "yuv420p",
            str(temp),
            data=b"".join(frame.tobytes() for frame in new),
        )
        temp.replace(part)
        del new

    report("Assembling MP4", percent=99)
    listing = root / "parts.txt"
    listing.write_text("".join(parts), encoding="ascii")
    ffmpeg(
        "-f",
        "concat",
        "-safe",
        "1",
        "-i",
        str(listing),
        "-c",
        "copy",
        "-movflags",
        "+faststart",
        str(root / "assembling.mp4"),
    )
    (root / "assembling.mp4").replace(root / "final.mp4")


if __name__ == "__main__":
    folder = Path(sys.argv[1])
    try:
        render(folder, json.loads((folder / "job.json").read_text(encoding="utf-8")))
    except Exception as exc:
        if "out of memory" in str(exc).lower():
            error = "Memory exhausted. Try Draft or KAIRO_LOW_VRAM=1."
        elif isinstance(exc, ValueError) and str(exc).startswith("Ultra"):
            error = str(exc)
        else:
            error = "Render failed. Check disk, model download and terminal details."
        report(error, failed=True)
        raise
