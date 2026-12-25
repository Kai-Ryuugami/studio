const $ = (q) => document.querySelector(q);
const form = $("form"),
  scene = $("textarea"),
  go = $("#go"),
  msg = $("#message"),
  video = $("video");
let chosen,
  submitting = false,
  urls = [];
scene.value = localStorage.scene || "";
scene.oninput = () => (localStorage.scene = scene.value);
$("#example").onclick = () => {
  scene.value =
    "On a rooftop at dusk, the courier catches a falling paper crane. The wind lifts their coat as they turn toward a sudden flash beyond the skyline. The camera arcs around to reveal their determined eyes.";
  scene.oninput();
};
$("#design").onchange = (e) => {
  const files = [...e.target.files];
  urls.forEach((url) => URL.revokeObjectURL(url));
  $("#thumbs").replaceChildren();
  const invalid = files.length > 3 || files.some((f) => f.size > 10485760);
  e.target.setCustomValidity(
    invalid ? "Choose up to 3 images of 10 MB or less." : "",
  );
  $("#pick").textContent = invalid
    ? "Too many or too large"
    : files.length
      ? "Change artwork"
      : "＋ Add character art";
  if (invalid) return;
  urls = files.map((f) => {
    const img = new Image();
    img.src = URL.createObjectURL(f);
    img.alt = f.name;
    $("#thumbs").append(img);
    return img.src;
  });
};
async function refresh() {
  try {
    const { ready, takes } = await (await fetch("/takes")).json();
    $("#connection").textContent = ready ? "● VEO 3.1" : "○ SETUP REQUIRED";
    if (!ready)
      msg.textContent =
        "Add GEMINI_API_KEY to .env and restart the studio. See README for setup.";
    const busy = takes.some((t) => t.state === "Rendering");
    go.disabled = !ready || busy || submitting;
    go.textContent = busy ? "Rendering…" : "✦　Generate animation";
    const current = takes.find((t) => t.id === chosen) || takes[0];
    if (!current) {
      $("#library").textContent =
        "Completed takes and their prompts will be saved here.";
      return;
    }
    const done = current.state === "Ready";
    video.hidden = $("a").hidden = !done;
    $("#slate").hidden = done;
    $("#slate").textContent =
      current.state === "Rendering"
        ? "RENDERING　 /　 VEO 3.1"
        : "RENDER STOPPED";
    $("#info").textContent =
      current.state + " · " + current.resolution + " · " + current.mood;
    if (done && video.dataset.id !== current.id) {
      $("a").href = video.src = "/film/" + current.id;
      $("a").download = "Kairo-" + current.id.slice(0, 8) + ".mp4";
      video.dataset.id = current.id;
    }
    if (!done) video.pause();
    $("#library").replaceChildren(
      ...takes.map((t, i) => {
        const b = document.createElement("button"),
          label = document.createElement("small");
        label.textContent =
          "TAKE " +
          (takes.length - i) +
          "　 /　 " +
          t.mood +
          " · " +
          t.resolution +
          " · " +
          t.state;
        b.append(label, t.scene);
        if (t === current) b.className = "selected";
        b.onclick = () => {
          chosen = t.id;
          refresh();
        };
        return b;
      }),
    );
  } catch {
    msg.textContent = "Studio disconnected. Check the server and reload.";
    go.disabled = true;
  }
}
form.onsubmit = async (e) => {
  e.preventDefault();
  if (!scene.value.trim()) {
    msg.textContent = "Describe the scene first.";
    return;
  }
  submitting = go.disabled = true;
  msg.textContent = "Sending references…";
  try {
    const res = await fetch("/takes", {
      method: "POST",
      body: new FormData(form),
      headers: { "X-Studio": "1" },
    });
    if (!res.ok) throw Error(await res.text());
    chosen = (await res.json()).id;
    msg.textContent = "";
  } catch (err) {
    msg.textContent = err.message;
  } finally {
    submitting = false;
    await refresh();
  }
};
await refresh();
setInterval(refresh, 5000);
