import express from "express";
import multer from "multer";
import sharp from "sharp";
import { GoogleGenAI } from "@google/genai";
import { setTimeout as wait } from "node:timers/promises";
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
  limits: { files: 3, fileSize: 10485760, fields: 4, fieldSize: 10000 },
});
const directions = {
  Cinema:
    "Use a restrained dolly and layered parallax, motivated rim lighting, rich blacks and luminous highlights.",
  Action:
    "Track the movement low and close. Stage a clear wind-up, explosive acceleration, a sharp impact pose and weighted follow-through.",
  Drama:
    "Ease from medium framing into a still close-up. Capture small changes of gaze, breath and expression in soft bounced light.",
};

export function studio(ai, dir = "renders", interval = 10000) {
  const app = express();
  mkdirSync(dir, { recursive: true });
  const db = resolve(dir, "takes.json");
  const takes = existsSync(db) ? JSON.parse(readFileSync(db, "utf8")) : [];
  function save() {
    writeFileSync(db + ".tmp", JSON.stringify(takes));
    renameSync(db + ".tmp", db);
  }
  for (const t of takes)
    if (t.state === "Rendering")
      t.state = "Interrupted. Check Google usage before retrying.";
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
  app.get("/takes", (req, res) => res.json({ ready: !!ai, takes }));
  app.get("/film/:id", (req, res) => {
    const t = takes.find((t) => t.id === req.params.id && t.state === "Ready");
    if (!t) return res.sendStatus(404);
    res.sendFile(resolve(dir, t.id + ".mp4"));
  });
  let busy = false;
  app.post("/takes", upload.array("design", 3), async (req, res) => {
    if (!ai)
      return res.status(503).send("Set GEMINI_API_KEY in .env and restart.");
    if (busy) return res.status(409).send("A take is already rendering.");
    const { scene, mood = "Cinema", resolution = "1080p" } = req.body;
    if (
      typeof scene !== "string" ||
      !scene.trim() ||
      scene.length > 2000 ||
      !req.files?.length ||
      typeof mood !== "string" ||
      !Object.hasOwn(directions, mood) ||
      !["720p", "1080p"].includes(resolution)
    )
      return res.status(400).send("Check your scene and character design.");
    busy = true;
    const refs = [];
    try {
      for (const file of req.files) {
        const img = sharp(file.buffer, { limitInputPixels: 32000000 });
        if (!["png", "jpeg", "webp"].includes((await img.metadata()).format))
          throw Error();
        const bytes = await img
          .rotate()
          .resize(1800, 1800, { fit: "inside", withoutEnlargement: true })
          .flatten({ background: "white" })
          .jpeg({ quality: 96 })
          .toBuffer();
        refs.push({
          image: {
            imageBytes: bytes.toString("base64"),
            mimeType: "image/jpeg",
          },
          referenceType: "ASSET",
        });
      }
    } catch {
      busy = false;
      return res
        .status(400)
        .send("Use valid JPEG, PNG or WebP images under 32 megapixels.");
    }
    const t = {
      id: crypto.randomUUID(),
      scene,
      mood,
      resolution,
      state: "Rendering",
      date: Date.now(),
    };
    takes.unshift(t);
    try {
      save();
      res.status(202).json(t);
      let operation = await ai.models.generateVideos({
        model: process.env.VEO_MODEL || "veo-3.1-generate-preview",
        prompt: [
          "Original theatrical Japanese 2D anime. Preserve the reference character’s face, silhouette, colors and costume throughout. Stage the character in the scene, omit the design sheet.",
          scene,
          directions[mood],
          "One continuous shot with a clear opening pose, readable action and a decisive final hold. Precise tapered ink lines, crisp two-tone cel shadows, painted environments, stable anatomy, articulated body motion, hair and cloth reacting to inertia. Synchronize environmental sound and foley.",
        ].join("\n"),
        config: {
          referenceImages: refs,
          aspectRatio: "16:9",
          resolution,
          durationSeconds: 8,
          numberOfVideos: 1,
          negativePrompt:
            "flicker, soft focus, distorted hands, duplicate limbs, identity drift, subtitles, text, static slideshow, 3D plastic surfaces",
        },
      });
      while (!operation.done) {
        if (Date.now() - t.date > 1800000) throw Error();
        await wait(interval);
        operation = await ai.operations.getVideosOperation({ operation });
      }
      const video = operation.response?.generatedVideos?.[0]?.video;
      if (!video)
        t.state =
          "No video returned. Check content restrictions and model access.";
      else {
        await ai.files.download({
          file: video,
          downloadPath: resolve(dir, t.id + ".mp4"),
        });
        t.state = "Ready";
      }
    } catch (e) {
      t.state =
        e.status === 429
          ? "Quota exceeded. Check Google billing."
          : "Render failed. Check API access, model and usage before retrying.";
      if (!res.headersSent) res.status(500).send("Cannot save take.");
    } finally {
      busy = false;
      save();
    }
  });
  app.use((err, req, res, next) =>
    res.status(400).send("Choose up to three images, 10 MB each."),
  );
  return app;
}
if (import.meta.url === pathToFileURL(process.argv[1]).href) {
  const apiKey = process.env.GEMINI_API_KEY;
  studio(apiKey ? new GoogleGenAI({ apiKey }) : null).listen(
    3000,
    "127.0.0.1",
    () => console.log("Studio at http://127.0.0.1:3000"),
  );
}
