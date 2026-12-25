"""Notebook tests without a Google account, network, or checkpoint downloads."""

import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from PIL import Image

import colab_studio as studio


class NotebookTest(unittest.TestCase):
    def test_gpu_preflight(self):
        with patch("colab_studio.subprocess.run") as run:
            result = run.return_value
            result.returncode = 0
            for output in ["", "Tesla T4\n2000000000"]:
                result.stdout = output
                with self.assertRaises(RuntimeError):
                    studio.check_gpu()
            result.stdout = "Tesla T4\n15000000000"
            studio.check_gpu()

    def test_take_resume(self):
        with tempfile.TemporaryDirectory() as folder:
            base = Path(folder)
            buf = io.BytesIO()
            Image.new("RGBA", (64, 64), (12, 140, 255, 0)).save(buf, "PNG")
            args = ("Look up", 12, "Cinema", "Draft", "720p")
            with self.assertRaises(ValueError):
                studio.new_take(base, [], *args)
            root = studio.new_take(base, [buf.getvalue()], *args)
            self.assertEqual(studio.latest(base), root)
            self.assertEqual(json.loads((root / "job.json").read_text())["seconds"], 12)
            with Image.open(root / "ref0.jpg") as ref:
                self.assertEqual(ref.getpixel((0, 0)), (255, 255, 255))
            (root / "assembling.mp4").touch()
            self.assertEqual(studio.latest(base), root)
            (root / "final.mp4").touch()
            with self.assertRaises(ValueError):
                studio.latest(base)

    def test_progress_survives_colab_line_handling(self):
        from contextlib import redirect_stdout
        import sys

        with (
            tempfile.TemporaryDirectory() as folder,
            redirect_stdout(io.StringIO()) as log,
        ):
            root = Path(folder)
            worker = root / "colab_worker.py"
            worker.write_text(
                """import json
for n, msg in [(0, 'Start'), (5, 'Step 1'), (5, 'Step 2'), (99, 'Step 18'), (99, 'Assembling MP4')]:
    print(json.dumps(dict(percent=n, message=msg)))
""",
                encoding="utf-8",
            )
            studio.run_worker(sys.executable, root, root, root)
            self.assertNotIn("\r", log.getvalue())
            self.assertEqual(
                log.getvalue().splitlines(),
                [
                    "  0%  Start",
                    "  5%  Step 1",
                    " 99%  Step 18",
                    " 99%  Assembling MP4",
                ],
            )

    def test_download_even_when_preview_fails(self):
        from unittest.mock import Mock
        import types

        viewer = types.ModuleType("IPython.display")
        viewer.Video = Mock(side_effect=TypeError("preview failed"))
        viewer.display = Mock()
        download = Mock()
        with (
            tempfile.TemporaryDirectory() as folder,
            patch.dict("sys.modules", {"IPython.display": viewer}),
        ):
            path = Path(folder) / "final.mp4"
            path.touch()
            studio.deliver(path, download)
            viewer.Video.assert_called_once_with(str(path), embed=True, width=640)
            download.assert_called_once_with(str(path))
