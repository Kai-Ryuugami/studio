import express from "express";
import multer from "multer";
import sharp from "sharp";
import { run, available } from "./local.mjs";
import { rmSync } from "node:fs";
import {
  mkdirSync,
  readFileSync,
  existsSync,
  writeFileSync,
  renameSync,
} from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";

const upload = multer({
  limits: { files: 3, fileSize: 10485760, fields: 5, fieldSize: 10000 },
});
const durations = [4, 8, 12, 16, 20, 30, 45, 60, 90, 120];
export function studio(worker, dir = "renders") {
  const app = express();
  mkdirSync(dir, { recursive: true });
  const db = resolve(dir, "takes.json");
  const takes = existsSync(db) ? JSON.parse(readFileSync(db, "utf8")) : [];
  function save() {
    writeFileSync(db + ".tmp", JSON.stringify(takes));
    renameSync(db + ".tmp", db);
  }
  const folder = (t) => resolve(dir, t.id);
  for (const t of takes) {
    if (t.state === "Rendering") {
      t.state = existsSync(resolve(folder(t), "job.json"))
        ? "Paused"
        : "Interrupted";
      t.message = "Server restarted";
    }
  }
  app.use((req, res, next) => {
    if (
      !["localhost", "127.0.0.1"].includes(req.hostname) ||
      (req.method === "POST" && req.get("X-Studio") !== "1")
    )
      return res.sendStatus(403);
    res.set(
      "Content-Security-Policy",
      "default-src 'self'; img-src 'self' blob:; frame-ancestors 'none'",
    );
    next();
  });
  app.use(express.static("public"));
  app.get("/takes", (req, res) => res.json({ ready: !!worker, takes }));
  app.get("/film/:id", (req, res) => {
    const t = takes.find((t) => t.id === req.params.id && t.state === "Ready");
    if (!t) return res.sendStatus(404);
    res.sendFile(resolve(dir, t.id + ".mp4"));
  });
  let active;
  async function launch(t) {
    const controller = new AbortController();
    active = { id: t.id, controller };
    t.state = "Rendering";
    t.message = "Starting local worker";
    try {
      save();
      await worker(
        folder(t),
        ({ message, percent }) => {
          t.message = message;
          if (Number.isFinite(percent)) t.percent = percent;
        },
        controller.signal,
      );
      renameSync(resolve(folder(t), "final.mp4"), resolve(dir, t.id + ".mp4"));
      t.state = "Ready";
      t.percent = 100;
      t.message = "";
    } catch (err) {
      t.state = controller.signal.aborted ? "Paused" : "Failed";
      t.message = controller.signal.aborted
        ? "Resume from the last completed segment."
        : err.message;
    } finally {
      active = null;
      save();
      if (t.state === "Ready")
        rmSync(folder(t), { recursive: true, force: true });
    }
  }

  app.post("/takes/:id/:action", (req, res) => {
    const t = takes.find((t) => t.id === req.params.id);
    if (!t) return res.sendStatus(404);
    if (req.params.action === "pause" && active?.id === t.id) {
      active.controller.abort();
      return res.sendStatus(202);
    }
    if (
      req.params.action === "resume" &&
      worker &&
      !active &&
      ["Paused", "Failed"].includes(t.state) &&
      existsSync(resolve(folder(t), "job.json"))
    ) {
      launch(t);
      return res.sendStatus(202);
    }
    res.sendStatus(409);
  });
  app.post("/takes", upload.array("design", 3), async (req, res) => {
    if (!worker) return res.status(503).send("Run npm run setup and restart.");
    if (active) return res.status(409).send("A take is already rendering.");
    const {
      scene,
      mood = "Cinema",
      resolution = "1080p",
      profile = "Studio",
      seconds = "16",
    } = req.body;
    if (
      typeof scene !== "string" ||
      !scene.trim() ||
      scene.length > 2000 ||
      !req.files?.length ||
      !["Cinema", "Action", "Drama"].includes(mood) ||
      !["720p", "1080p"].includes(resolution) ||
      !["Draft", "Studio", "Ultra"].includes(profile) ||
      typeof seconds !== "string" ||
      !durations.includes(Number(seconds))
    )
      return res
        .status(400)
        .send("Check your scene, settings and character design.");
    const t = {
      id: crypto.randomUUID(),
      scene,
      mood,
      resolution,
      seconds: Number(seconds),
      profile,
      seed: crypto.getRandomValues(new Uint32Array(1))[0],
      date: Date.now(),
      percent: 0,
    };
    active = { preparing: true };
    try {
      mkdirSync(folder(t));
      for (const [i, file] of req.files.entries()) {
        const img = sharp(file.buffer, { limitInputPixels: 32000000 });
        const meta = await img.metadata();
        if (
          !["png", "jpeg", "webp"].includes(meta.format) ||
          Math.min(meta.width, meta.height) < 16
        )
          throw Error();
        await img
          .rotate()
          .resize(1800, 1800, { fit: "inside", withoutEnlargement: true })
          .flatten({ background: "white" })
          .jpeg({ quality: 96 })
          .toFile(resolve(folder(t), "ref" + i + ".jpg"));
      }
      writeFileSync(resolve(folder(t), "job.json"), JSON.stringify(t));
    } catch {
      active = null;
      rmSync(folder(t), { recursive: true, force: true });
      return res
        .status(400)
        .send(
          "Could not save artwork. Check disk space and use valid JPEG, PNG or WebP images under 32 megapixels.",
        );
    }
    takes.unshift(t);
    launch(t);
    res.status(202).json(t);
  });
  app.use((err, req, res, next) =>
    res.status(400).send("Choose up to three images, 10 MB each."),
  );
  app.locals.stop = () => active?.controller?.abort();
  return app;
}

if (process.argv[1] && import.meta.url === pathToFileURL(process.argv[1]).href) {
  const app = studio(available() ? run : null);
  const server = app.listen(3000, "127.0.0.1", () =>
    console.log("Studio at http://127.0.0.1:3000"),
  );
  for (const event of ["SIGINT", "SIGTERM"])
    process.once(event, () => {
      app.locals.stop();
      server.close();
    });
}
