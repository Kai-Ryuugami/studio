# Kairo Anime Studio

Create an eight-second 16:9 anime shot from character art and a scene description. The local Node app sends up to three reference images to Google Veo 3.1. Default output is 1080p. Choose 720p for drafts.

## First launch

Install [Node.js 24 LTS](https://nodejs.org/) and get a [Gemini API key](https://aistudio.google.com/apikey) for a billed project with [Veo access](https://ai.google.dev/gemini-api/docs/video). Review [pricing](https://ai.google.dev/gemini-api/docs/pricing) before rendering. Each submission requests one paid video.

1. Download and extract this repository or clone it. Open a terminal in its root folder.
2. Run `npm ci`.
3. Create a plain text file named `.env` beside package.json with one line, `GEMINI_API_KEY=your_key_here`. Replace the placeholder privately. Never commit your key.
4. Run `npm start` and open http://127.0.0.1:3000. Keep the terminal running through download.

## Direct a shot

Upload one clean character drawing or select front, profile and three-quarter views of the same character together. Use JPG, PNG or WebP up to 10 MB and 32 megapixels each. Describe one action and where it ends. For example, “A gust scatters the letters across a station platform. She catches the last envelope against her chest as the train rushes by.”

Cinema emphasizes depth and lighting. Action emphasizes timing and follow-through. Drama favors facial acting. Choose Generate animation, then select a take to play or download its MP4. Reuse the same references for the next shot. Motion, audio, resolution support and likeness depend on the model. This is a shot generator with a take library. Assemble longer sequences in a video editor.

## Storage and troubleshooting

The app binds to loopback for one local user. GitHub hosts the source. Do not expose the server publicly. The browser remembers the last scene in local storage. Uploads are normalized in memory and sent with the prompt to Google. The server saves prompts and MP4s under renders/ until you remove that folder with the server stopped. Back up any takes you want first.

If generation fails, check your region, project quota, billing and model availability. The default model is veo-3.1-generate-preview. Override VEO_MODEL in .env if Google changes the ID to another reference-compatible version. Restart after configuration changes. Closing the tab is fine. Stopping the server interrupts retrieval and does not cancel billing. Check usage before resubmitting after a failure or 30-minute timeout.

Run `npm test` for a local HTTP integration test with a simulated provider. No credits needed.
