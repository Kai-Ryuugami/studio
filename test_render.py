"""Exercise real Wan inference and FFmpeg with tiny, random CPU weights, offline."""

import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import torch
from diffusers import (
    AutoencoderKLWan,
    UniPCMultistepScheduler,
    WanVACEPipeline,
    WanVACETransformer3DModel,
)
from tokenizers import Tokenizer, models
from transformers import PreTrainedTokenizerFast, UMT5Config, UMT5EncoderModel
import render
from PIL import Image


def tiny():
    torch.set_num_threads(2)
    torch.manual_seed(1)
    model = WanVACETransformer3DModel(
        num_attention_heads=2,
        attention_head_dim=12,
        in_channels=16,
        out_channels=16,
        text_dim=32,
        ffn_dim=32,
        num_layers=2,
        vace_layers=[0],
        vace_in_channels=96,
    )
    vae = AutoencoderKLWan(
        base_dim=4,
        dim_mult=[1] * 4,
        num_res_blocks=1,
        temperal_downsample=[False, True, True],
    )
    tokenizer = PreTrainedTokenizerFast(
        tokenizer_object=Tokenizer(models.WordLevel({"?": 0, "_": 1}, unk_token="?")),
        pad_token="_",
        unk_token="?",
    )
    text = UMT5EncoderModel(
        UMT5Config(vocab_size=2, d_model=32, num_layers=1, num_heads=2, d_kv=8, d_ff=32)
    )
    pipe = WanVACEPipeline(
        transformer=model,
        vae=vae,
        tokenizer=tokenizer,
        text_encoder=text,
        scheduler=UniPCMultistepScheduler(
            prediction_type="flow_prediction", use_flow_sigmas=True
        ),
    )
    pipe.set_progress_bar_config(disable=True)
    return pipe


class RenderTest(unittest.TestCase):
    def test_beats(self):
        beats = list(
            render.prompts(dict(scene="Runs. Jumps. Lands.", mood="Action"), 3)
        )
        for prompt, word in zip(beats, ["Runs", "Jumps", "Lands"]):
            self.assertIn(word, prompt)

    @patch.dict(render.PROFILES, {"Test": (32, 16, 2, "test")})
    def test_movie(self):
        job = dict(
            scene="Walk. Run. Stop.",
            seconds=10,
            seed=9,
            mood="Cinema",
            profile="Test",
            resolution="720p",
        )
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            Image.new("RGB", (32, 32), "blue").save(root / "ref0.jpg")
            Image.new("RGB", (64, 32), "red").save(root / "ref1.jpg")
            snapshot = root / "snapshot"
            tiny().save_pretrained(snapshot)
            with (
                patch("huggingface_hub.snapshot_download", return_value=str(snapshot)),
                patch("huggingface_hub.constants.HF_HUB_CACHE", str(root)),
                patch("torch.cuda.is_available", return_value=False),
            ):
                pipe = render.load_model("1.3")
            render.render(root, job, lambda _: pipe)
            first = root / "part0.mp4"
            stamp = first.stat().st_mtime_ns
            (root / "part2.mp4").unlink()
            render.render(root, job, lambda _: pipe)
            self.assertEqual(stamp, first.stat().st_mtime_ns)
            film = str(root / "final.mp4")
            frames, seconds = render.imageio_ffmpeg.count_frames_and_secs(film)
            self.assertEqual((frames, seconds), (160, 10))
            reader = render.imageio_ffmpeg.read_frames(film)
            self.assertEqual(next(reader)["size"], (1280, 720))
            reader.close()

    @patch.dict(render.PROFILES, {"Test": (32, 16, 2, "test")})
    def test_colab_stages(self):
        from colab_worker import staged

        job = dict(
            scene="Run. Jump.",
            opening_frame=True,
            seconds=8,
            seed=1,
            mood="Action",
            profile="Test",
            resolution="720p",
        )
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            snapshot = root / "snapshot"
            tiny().save_pretrained(snapshot)
            Image.new("RGB", (64, 64), "red").save(root / "ref0.jpg")
            worker = staged(
                str(snapshot),
                render.prompts(job, 2),
                torch.device("cpu"),
                torch.float16,
            )
            render.render(root, job, lambda _: worker)
            self.assertEqual(
                render.imageio_ffmpeg.count_frames_and_secs(str(root / "final.mp4")),
                (128, 8),
            )
