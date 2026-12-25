import test from "node:test";
import assert from "node:assert/strict";
import { mkdtempSync, writeFileSync, rmSync } from "node:fs";
import { tmpdir } from "node:os";
import sharp from "sharp";
import { studio } from "./server.mjs";
import { setTimeout as wait } from "node:timers/promises";

test("reference to take and local library", async (t) => {
  const dir = mkdtempSync(tmpdir() + "/studio-");
  let request;
  const ai = {
    models: {
      generateVideos: async (r) => {
        request = r;
        return { done: false };
      },
    },
    operations: {
      getVideosOperation: async () => ({
        done: true,
        response: { generatedVideos: [{ video: { uri: "fixture" } }] },
      }),
    },
    files: {
      download: async ({ downloadPath }) =>
        writeFileSync(downloadPath, "test-video"),
    },
  };
  function start(provider) {
    const server = studio(provider, dir, 5).listen(0);
    t.after(() => server.close());
    return "http://127.0.0.1:" + server.address().port;
  }
  t.after(() => rmSync(dir, { recursive: true }));
  const url = start(ai);
  const body = new FormData();
  body.set("scene", "Run into the wind");
  const post = { method: "POST", headers: { "X-Studio": "1" }, body };
  body.set("design", new Blob(["garbage"]), "fake.png");
  assert.equal((await fetch(url + "/takes", post)).status, 400);
  assert.equal(
    (await fetch(url + "/takes", { ...post, headers: {} })).status,
    403,
  );
  const png = await sharp({
    create: { width: 64, height: 64, channels: 3, background: "red" },
  })
    .png()
    .toBuffer();
  body.set("design", new Blob([png]), "art.png");
  const res = await fetch(url + "/takes", post);
  assert.equal(res.status, 202);
  const { id } = await res.json();
  assert.match(request.prompt, /Run into the wind/);
  assert.equal(request.config.referenceImages[0].referenceType, "ASSET");
  assert.equal(request.config.resolution, "1080p");
  for (let i = 0; i < 50; i++) {
    if ((await (await fetch(url + "/takes")).json()).takes[0].state === "Ready")
      break;
    await wait(10);
  }
  const restarted = start(null);
  assert.equal((await fetch(restarted + "/takes", post)).status, 503);
  const film = await fetch(restarted + "/film/" + id, {
    headers: { range: "bytes=0-3" },
  });
  assert.equal(film.status, 206);
  assert.equal(await film.text(), "test");
  assert.equal((await fetch(url + "/.env")).status, 404);
});
