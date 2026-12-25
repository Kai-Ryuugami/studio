import { spawn, spawnSync } from "node:child_process";
import { createInterface } from "node:readline";
import { existsSync } from "node:fs";
import { resolve } from "node:path";

export const python = resolve(
  process.platform === "win32"
    ? ".venv/Scripts/python.exe"
    : ".venv/bin/python",
);

export function available() {
  return (
    existsSync(python) &&
    spawnSync(
      python,
      [
        "-c",
        "import imageio_ffmpeg, torch, transformers, diffusers, accelerate, ftfy, PIL",
      ],
      { stdio: "inherit" },
    ).status === 0
  );
}

export function run(folder, onUpdate, signal) {
  return new Promise((accept, reject) => {
    const child = spawn(python, ["-u", "render.py", folder], {
      stdio: ["ignore", "pipe", "inherit"],
    });
    const stop = () => child.kill();
    signal.addEventListener("abort", stop, { once: true });
    let failure;
    const lines = createInterface({ input: child.stdout });
    lines.on("line", (line) => {
      let event;
      try {
        event = JSON.parse(line);
      } catch {
        return;
      }
      if (!event?.message) return;
      if (event.failed) failure = event.message;
      else onUpdate(event);
    });
    child.on("error", () =>
      reject(Error("Cannot launch Python. Run npm run setup.")),
    );
    child.on("close", (code) => {
      signal.removeEventListener("abort", stop);
      if (code === 0) accept();
      else
        reject(
          Error(
            failure ||
              "Worker stopped. Check available memory and the server terminal.",
          ),
        );
    });
  });
}
