import test from "node:test";
import assert from "node:assert/strict";
import {
  existsSync,
  mkdtempSync,
  writeFileSync,
  readFileSync,
  rmSync,
} from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import sharp from "sharp";
import { studio } from "./server.mjs";
import { setTimeout as wait } from "node:timers/promises";

test("offline studio lifecycle", async (t) => {
  const dir = mkdtempSync(join(tmpdir(), "studio-"));
  const headers = { "X-Studio": "1" };
  const post = { method: "POST", headers };
  const legacy = { id: "old", state: "Ready", scene: "Forest" };
  writeFileSync(join(dir, "takes.json"), JSON.stringify([legacy]));
  writeFileSync(join(dir, "old.mp4"), "previous");
  function start(worker) {
    const server = studio(worker, dir).listen(0);
    t.after(() => server.close());
    return "http://127.0.0.1:" + server.address().port;
  }
  t.after(() => rmSync(dir, { recursive: true, force: true }));
  const body = new FormData();
  body.set("scene", "Run into the wind");
  const upload = { ...post, body };
  body.set("design", new Blob(["garbage"]), "fake.png");
  let first;
  const url = start(async (folder, report, signal) => {
    first = JSON.parse(readFileSync(join(folder, "job.json")));
    report({ message: "Test", percent: 34 });
    await new Promise((_, reject) =>
      signal.addEventListener("abort", () => reject(Error("Paused"))),
    );
  });
  assert.equal((await fetch(url + "/takes", upload)).status, 400);
  assert.equal(
    (await fetch(url + "/takes", { ...upload, headers: {} })).status,
    403,
  );
  const png = await sharp({
    create: { width: 64, height: 64, channels: 3, background: "red" },
  })
    .png()
    .toBuffer();
  body.set("design", new Blob([png]), "art.png");
  body.set("seconds", "123");
  assert.equal((await fetch(url + "/takes", upload)).status, 400);
  body.set("seconds", "120");
  const res = await fetch(url + "/takes", upload);
  assert.equal(res.status, 202);
  const { id, percent } = await res.json();
  assert.equal(percent, 34);
  assert.equal(first.seconds, 120);
  assert.equal(first.profile, "Studio");
  assert.equal((await fetch(url + "/takes", upload)).status, 409);
  assert.equal(
    (await fetch(url + "/takes/" + id + "/pause", post)).status,
    202,
  );
  await wait(20);
  const restarted = start(async (folder) => {
    const job = JSON.parse(readFileSync(join(folder, "job.json")));
    assert.deepEqual(job, first);
    assert.ok(existsSync(join(folder, "ref0.jpg")));
    writeFileSync(join(folder, "final.mp4"), "test-video");
  });
  assert.equal(
    (await (await fetch(restarted + "/takes")).json()).takes[0].state,
    "Paused",
  );
  assert.equal(
    (await fetch(restarted + "/takes/" + id + "/resume", post)).status,
    202,
  );
  const film = await fetch(restarted + "/film/" + id, {
    headers: { range: "bytes=0-3" },
  });
  assert.equal(film.status, 206);
  assert.equal(await film.text(), "test");
  assert.ok(!existsSync(join(dir, id)));
  assert.equal(await (await fetch(restarted + "/film/old")).text(), "previous");
  assert.equal((await fetch(url + "/.env")).status, 404);
  assert.equal((await fetch(start(null) + "/takes", upload)).status, 503);
});
