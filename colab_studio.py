"""Notebook controls. Only the worker imports the rendering dependencies."""

import io
import json
import os
import secrets
import shutil
import subprocess
import sys
import tempfile
import time
from pathlib import Path


def check_gpu():
    result = subprocess.run(
        [
            sys.executable,
            "-c",
            """
import torch
if torch.cuda.is_available():
    print(torch.cuda.get_device_name(), flush=True)
    print(torch.cuda.mem_get_info()[0])
""",
        ],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode or not result.stdout.strip():
        raise RuntimeError(
            "No CUDA GPU connected. In Colab choose Runtime → Change runtime type → T4 GPU. "
            "If Google has no free GPU available, try again later."
        )
    name, available = result.stdout.strip().splitlines()[-2:]
    print(f"{name} · {int(available) / 2**30:.1f} GiB free")
    if int(available) < 12 * 2**30:
        raise RuntimeError(
            "Less than 12 GiB of GPU memory free. Disconnect and delete the runtime, then reconnect to a fresh T4."
        )


def setup(source, session):
    env = session / "packages"
    python = env / "bin/python"
    if not (env / ".ready").exists():
        print("Preparing rendering packages with Colab’s existing CUDA PyTorch…")
        subprocess.run(
            [
                sys.executable,
                "-m",
                "venv",
                "--without-pip",
                "--system-site-packages",
                str(env),
            ],
            check=True,
        )
        subprocess.run(
            [
                sys.executable,
                "-m",
                "pip",
                "--python",
                str(python),
                "install",
                "--quiet",
                "-r",
                str(source / "requirements.txt"),
            ],
            check=True,
        )
        subprocess.run(
            [
                str(python),
                "-c",
                "import torch, imageio_ffmpeg; from diffusers import WanVACEPipeline; assert torch.cuda.is_available()",
            ],
            check=True,
        )
        (env / ".ready").touch()
    return python


def new_take(
    base, uploads, scene, seconds, mood, profile, resolution, opening_frame=False
):
    from PIL import Image, ImageOps

    if not 1 <= len(uploads) <= 3:
        raise ValueError("Select one to three character images together.")
    images = []
    for data in uploads:
        if len(data) > 10 * 1024**2:
            raise ValueError("Keep each image under 10 MB.")
        with Image.open(io.BytesIO(data), formats=["PNG", "JPEG", "WEBP"]) as original:
            if original.width * original.height > 32_000_000 or min(original.size) < 16:
                raise ValueError(
                    "Use images at least 16 pixels per side and up to 32 megapixels."
                )
            image = ImageOps.exif_transpose(original).convert("RGBA")
            image.thumbnail((1800, 1800))
            flat = Image.new("RGB", image.size, "white")
            flat.paste(image, mask=image.getchannel("A"))
            images.append(flat)
    root = base / (
        time.strftime("%Y%m%d-%H%M%S", time.gmtime()) + "-" + secrets.token_hex(3)
    )
    root.mkdir(parents=True)
    for i, image in enumerate(images):
        image.save(root / f"ref{i}.jpg", quality=96)
    job = {
        "scene": scene.strip(),
        "seconds": int(seconds),
        "mood": mood,
        "profile": profile,
        "resolution": resolution,
        "seed": secrets.randbits(32),
        "opening_frame": opening_frame,
    }
    (root / "job.json").write_text(json.dumps(job), encoding="utf-8")
    return root


def latest(base):
    for path in sorted(base.glob("*/job.json"), reverse=True):
        if not (path.parent / "final.mp4").exists():
            return path.parent
    raise ValueError(
        "No unfinished take here. Check the Drive setting or clear Resume_latest."
    )


def run_worker(python, source, root, session):
    env = dict(
        os.environ,
        HF_HOME=str(session / "models"),
        HF_HUB_CACHE=str(session / "models" / "hub"),
        USE_TF="0",
        USE_FLAX="0",
        HF_HUB_DOWNLOAD_TIMEOUT="120",
        PYTHONUNBUFFERED="1",
    )
    with subprocess.Popen(
        [str(python), str(source / "colab_worker.py"), str(root)],
        env=env,
        stdout=subprocess.PIPE,
        text=True,
    ) as child:
        try:
            last_percent = None
            for line in child.stdout:
                try:
                    event = json.loads(line)
                except ValueError:
                    print(line.rstrip())
                    continue
                if "percent" in event:
                    # A trailing carriage return erases the step in Colab output.
                    # Limit long jobs to one line per percentage point.
                    if (
                        event["percent"] != last_percent
                        or event["message"] == "Assembling MP4"
                    ):
                        last_percent = event["percent"]
                        print(f"{last_percent:3}%  {event['message']}", flush=True)
                else:
                    print(event["message"], flush=True)
            if child.wait():
                raise RuntimeError(
                    "Render stopped. Check the message above. Select Resume_latest to retry with completed segments."
                )
        finally:
            if child.poll() is None:
                child.terminate()
                try:
                    child.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    child.kill()


def launch(
    source,
    scene,
    seconds,
    mood,
    profile,
    resolution,
    save_drive,
    resume,
    opening_frame=False,
):
    from google.colab import drive, files

    if not resume and not 1 <= len(scene.strip()) <= 2000:
        raise ValueError("Write a scene of 1–2,000 characters first.")
    check_gpu()
    session = Path("/content/kairo")
    session.mkdir(exist_ok=True)
    cached = sum(
        p.stat().st_size
        for p in (session / "models").glob(
            "hub/models--Wan-AI--Wan2.1-VACE-1.3B-diffusers/blobs/*"
        )
        if p.is_file()
    )
    if shutil.disk_usage(session).free + cached < 23_000_000_000:
        raise RuntimeError(
            "Free up space on the Colab runtime. A first run needs about 23 GB available."
        )
    base = session / "takes"
    if save_drive:
        drive.mount("/content/drive")
        base = Path("/content/drive/MyDrive/Kairo Studio")
    if resume:
        root = latest(base)
    else:
        print("Choose 1–3 character drawings together (PNG, JPEG or WebP).")
        with tempfile.TemporaryDirectory() as temp:
            uploads = files.upload(target_dir=temp)
            root = new_take(
                base,
                list(uploads.values()),
                scene,
                seconds,
                mood,
                profile,
                resolution,
                opening_frame,
            )
    print("Take folder:", root)
    python = setup(source, session)
    run_worker(python, source, root, session)
    deliver(root / "final.mp4", files.download)


def deliver(film, download):
    print("\nReady. Downloading", film)
    try:
        if film.stat().st_size < 15_000_000:
            from IPython.display import Video, display

            # Colab IPython checks the first positional argument with os.path.exists.
            display(Video(str(film), embed=True, width=640))
    except Exception as error:
        print("Inline preview unavailable:", error)
    finally:
        download(str(film))
