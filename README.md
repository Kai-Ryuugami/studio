# Kairo Anime Studio

[![Open in Colab](https://colab.research.google.com/assets/colab-badge.svg)](https://colab.research.google.com/github/Kai-Ryuugami/studio/blob/main/Kairo.ipynb)

Turn character art and a scene description into a **4–120 second** silent anime MP4. Use Google Colab in your browser or run locally. Both options use open-source Wan 2.1 VACE models and require no paid API key.

## Run in your browser

1. Click **Open in Colab**, sign in to Google and check **Runtime → Change runtime type → T4 GPU**.
2. Enter your scene and press **▶** on the form. Review the GitHub notebook warning and choose one to three drawings together when prompted. Start with **4 seconds · Draft**.
3. Keep the notebook open. The MP4 downloads automatically. If your browser blocks it, look for `final.mp4` inside the printed take folder.

The badge opens the notebook in one click. Google requires you to start execution. No Node.js setup or local GPU is needed. The notebook downloads [Wan VACE 1.3B](https://huggingface.co/Wan-AI/Wan2.1-VACE-1.3B-diffusers) (about 19 GB) to the Google runtime. It encodes text before loading the video model to reduce peak memory. Draft and Studio are available. Ultra stays local.

**Keep the composition** · For a complete scene illustration, enable **Opening_frame** to center-crop the first image to widescreen and use it as the starting frame. Leave it off for character sheets. Later frames may still drift.

**Longer scenes** · Try 12 or 16 seconds next. For longer work, select **Save_to_Drive** before rendering to keep the input art, prompt, checkpoints and MP4 in **My Drive → Kairo Studio**. After a disconnect, select both **Save_to_Drive** and **Resume_latest** and run the form again. Only completed segments are reused. A fresh runtime downloads the weights again.

**Privacy and availability** · Google processes the files in Colab. Temporary files disappear when the runtime is deleted. Drive storage is optional and needs your authorization. Free GPU availability and session length vary. A 120-second take may require multiple sessions. [Colab usage limits](https://research.google.com/colaboratory/faq.html#resource-limits)

## Start here

For **local installation** your computer supplies the processing power, storage and electricity. The local app also supports [Wan VACE 14B](https://huggingface.co/Wan-AI/Wan2.1-VACE-14B-diffusers). Both checkpoints are Apache 2.0.

Use a 64-bit Windows or Linux computer with [Node.js 24 LTS](https://nodejs.org/) and [Python 3.12](https://www.python.org/downloads/) including pip and venv. Python 3.10–3.12 is supported. An NVIDIA GPU with a current CUDA-compatible driver is strongly recommended. CPU rendering can take hours or longer per segment and requires substantial RAM.

1. [Download the source](https://github.com/Kai-Ryuugami/studio/archive/refs/heads/main.zip), extract it and open a terminal in the folder containing package.json. If updating a Git checkout, pull main first. Existing local takes in renders/ remain playable. The previous .env file is no longer read.
2. Run these commands in order.

```sh
npm ci
npm run setup
npm start
```

3. Open **http://127.0.0.1:3000**. On subsequent launches, run only `npm start`.
4. Select one to three clear drawings of the same character, describe the action and click **Generate animation**. For a hardware check, start with **Draft** and **4 sec**. Each input can be a JPG, PNG or WebP up to 10 MB and 32 megapixels.

Setup creates an isolated Python environment and installs PyTorch, Diffusers and bundled FFmpeg. The first render downloads the selected public weights from Hugging Face. Keep the terminal open. Subsequent renders reuse the cached weights and can run offline. No prompts or artwork are uploaded to the model host.

## Choose a preset

| Preset | Model | Generated pixels | Steps | Approx. weight download |
| --- | --- | --- | --- | --- |
| Draft | 1.3B | 512 × 288 | 18 | 19 GB |
| Studio (default) | 1.3B | 832 × 480 | 30 | Same files as Draft |
| Ultra | 14B | 1280 × 720 | 35 | 75 GB |

Allow additional space for dependencies, temporary files and exports. For the smaller model, plan for 32 GB system RAM and a CUDA GPU with 16 GB VRAM as a starting point. These are estimates. Ultra requires CUDA and substantially more memory. On limited VRAM, try sequential offload below. All outputs are 16 fps H.264. FFmpeg scales and center-crops to 16:9 at 720p or 1080p. Enlargement cannot create native 1080p detail. Wan VACE does not generate sound.

## Direct longer scenes

Start with the default 16 seconds. One description works, or write a sequence of actions on separate lines. For example, use the following four lines for four linked segments.

> A courier leans into the wind on a rooftop at sunset. A paper crane glides into view.
>
> The courier reaches up and catches the crane with both hands.
>
> A blue flash reflects in the courier's eyes as they look up.
>
> The camera eases back as the courier faces the distant skyline.
>

Cinema favors depth and lighting, Action favors dynamic tracking, and Drama favors expressions. Kairo distributes the lines or sentences in order across segments of up to four seconds. Short prompts may span several segments. Each segment uses the original art and, after the opening, the last nine frames as masked context. Only newly generated frames enter the final video. A two-minute take needs 30 generations. Character likeness and motion may drift across joins. Review short drafts before committing to a long take.

**Pause render** stops the current worker. **Resume render** reuses completed segments and restarts the unfinished one. You can close the browser while the server runs. Use the take library to reopen a render or download a completed MP4.

## Local files and troubleshooting

- Run one server on loopback only. It stores metadata and MP4s under `renders/`. Paused and failed jobs keep normalized reference images and checkpoints there for resuming. Successful jobs remove their working files. The browser keeps the last scene in local storage. Keep private material out of Git.
- Model files use the standard Hugging Face cache. Set `HF_HOME` to a large drive before starting if needed. If a download is interrupted, check the terminal, free disk space and resume.
- If setup finds the wrong Python, set `KAIRO_PYTHON` to the Python 3.12 executable before setup. CUDA 12.8 wheels are selected when nvidia-smi detects a GPU. Set `KAIRO_TORCH` to `cu126` or `cpu` before a fresh setup to override.
- For GPU memory errors, stop the server and launch with `KAIRO_LOW_VRAM=1 npm start` on Linux or `$env:KAIRO_LOW_VRAM="1"; npm start` in PowerShell. This trades speed for lower GPU memory use. If necessary, create a new take with Draft.
- Run `npm test` for HTTP and library tests. Run `.venv/bin/python -m unittest test_render` on Linux or `.venv\Scripts\python.exe -m unittest test_render` on Windows for offline pipeline, frame-count and resume tests. These use tiny random weights to verify mechanics without downloading production checkpoints.
