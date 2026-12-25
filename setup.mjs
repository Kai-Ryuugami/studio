import { spawnSync } from "node:child_process";
import { python } from "./local.mjs";
const windows = process.platform === "win32";
const command = process.env.KAIRO_PYTHON || (windows ? "py" : "python3");
function exec(bin, ...args) {
  const result = spawnSync(bin, args, { stdio: "inherit" });
  if (result.error) throw result.error;
  if (result.status !== 0) process.exit(result.status ?? 1);
}
exec(
  command,
  "-c",
  'import sys; assert (3,10)<=sys.version_info[:2]<=(3,12), "Select Python 3.10 to 3.12 with KAIRO_PYTHON"',
);
exec(command, "-m", "venv", ".venv");
const pip = (...args) => exec(python, "-m", "pip", "install", ...args);
pip("--upgrade", "pip");
const cuda = spawnSync("nvidia-smi", ["-L"], { stdio: "ignore" }).status === 0;
const build = process.env.KAIRO_TORCH || (cuda ? "cu128" : "cpu");
if (!["cpu", "cu126", "cu128"].includes(build))
  throw Error("Choose cpu, cu126 or cu128");
const source =
  process.platform === "darwin"
    ? []
    : ["--index-url", "https://download.pytorch.org/whl/" + build];
pip("torch==2.8.0", ...source);
pip("-r", "requirements.txt");
exec(
  python,
  "-c",
  'import torch, imageio_ffmpeg; from diffusers import WanVACEPipeline; print("Renderer ready:",torch.cuda.get_device_name() if torch.cuda.is_available() else "CPU (very slow)")',
);
