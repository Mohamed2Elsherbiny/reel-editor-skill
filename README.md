# Reel Editor Skill

[![Tests](https://github.com/aliibtisam1001/reel-editor-skill/actions/workflows/tests.yml/badge.svg?branch=main&event=push)](https://github.com/aliibtisam1001/reel-editor-skill/actions/workflows/tests.yml)

A portable AI-agent skill that turns talking-head videos into vertical reels with
animated titles, short captions, highlighted words, lists, and graphics.

The agent understands the speech and writes the edit. The Python helper prepares
the footage, checks the layout, and renders the MP4.

**[Download the v1.0.0 skill ZIP](https://github.com/aliibtisam1001/reel-editor-skill/releases/download/v1.0.0/reel-editor-skill-1.0.0.zip)** (~165 KB) · [Release notes](https://github.com/aliibtisam1001/reel-editor-skill/releases/tag/v1.0.0)

Extract the ZIP and follow the [standalone skill setup](#option-b-install-it-as-a-skill-in-another-agent) below.

**Output target:** 1080 x 1920, 30 fps, speech near -14 LUFS.

**Motion is included by default:** an ordinary reel-edit request tells the agent
to add subtle punch-in zooms, animated captions, and graphic/list reveals timed
to the speech. Users do not need to request these separately. The agent adapts
the pacing to the words and framing, and respects requests for minimal motion.

## 1. Install the required software

| Software | Required version | Check installation |
| --- | --- | --- |
| [Python](https://www.python.org/downloads/) | 3.10 or newer | `python --version` |
| [Node.js](https://nodejs.org/) with npm | 22.19 or newer | `node --version` and `npm --version` |
| [FFmpeg](https://ffmpeg.org/download.html), including FFprobe | Available on PATH | `ffmpeg -version` and `ffprobe -version` |

On Windows, enable **Add Python to PATH** in the Python installer. Make sure the
folder containing `ffmpeg` and `ffprobe` is also on PATH. Reopen your terminal
after installation. If your system uses `python3`, substitute it for `python`
throughout this guide.

The agent needs local file access and permission to run commands. For speech,
it needs audio-inspection tools, a timed transcript, or a local transcription
model. A chat-only LLM without those execution tools cannot run the editor.

## 2. Choose how to use it

### Option A: Open the cloned repository

Clone the repository:

```sh
git clone "https://github.com/aliibtisam1001/reel-editor-skill.git"
cd reel-editor-skill
npm install
python .agents/skills/reel-editor/scripts/reel.py doctor
```

If you downloaded the repository as a ZIP, extract it, open a terminal inside
the extracted repository folder, and run the last two commands.

Check that `doctor` reports `"ok": true`. Then open this folder in your coding
agent and give it this prompt, replacing the video path:

```text
Read .agents/skills/reel-editor/SKILL.md and use it to edit my video:
"/absolute/path/to/my-video.mov"

Keep the work in reel_work/my-video and save the final MP4 in renders/.
```

For Windows, use your video's full Windows path inside the quotes.

### Option B: Install it as a skill in another agent

1. Download the [v1.0.0 skill ZIP](https://github.com/aliibtisam1001/reel-editor-skill/releases/download/v1.0.0/reel-editor-skill-1.0.0.zip), extract it, and copy the included `reel-editor/` folder
   into the skill location supported by your agent. If using a clone instead,
   copy `.agents/skills/reel-editor/`. Keep `SKILL.md`, `scripts/`, `references/`,
   `resources/`, `LICENSE`, `package.json`, and `package-lock.json` together.
2. Follow that agent's procedure for loading or reloading installed skills.
3. Replace `<skill_dir>` below with the absolute path to the copied folder:

   ```sh
   python "<skill_dir>/scripts/reel.py" setup
   python "<skill_dir>/scripts/reel.py" doctor
   ```

4. Ask the agent to use the `reel-editor` skill with your local video path. If it
   does not discover the skill automatically, ask it to read the copied
   `SKILL.md` explicitly.

The copied skill is self-contained; it does not need the rest of this repository
or the original reel projects. `setup` installs the pinned Hyperframes CLI inside
that skill folder. Use a writable installation location.

**Use either installation option. You do not need to install both.**

## 3. What happens when you request an edit

1. **Prepare:** FFmpeg converts the footage to vertical SDR video, prepares
   stereo audio toward -14 LUFS, and extracts audio and frame grids.
2. **Edit:** The agent inspects the speech and framing, then writes timed
   captions, animated titles, chapter graphics, and speech-timed punch-in zooms
   and emphasis cues automatically as part of the edit.
3. **Check:** Hyperframes checks the compositions and captures contact sheets
   for the agent to inspect and correct.
4. **Render:** The helper exports an MP4 and reports its dimensions, frame rate,
   duration, and measured loudness.

`reel.py` alone does not invent a custom edit or transcribe speech. Its speech
energy file is not a transcript. See
[SKILL.md](.agents/skills/reel-editor/SKILL.md) for the optional local Whisper
command when the agent cannot inspect audio directly.

## Try it without your own video

From the repository root:

```sh
python .agents/skills/reel-editor/scripts/reel.py sample reel_work/sample
python .agents/skills/reel-editor/scripts/reel.py verify reel_work/sample "0.2,2,4.5,7.5,10.5"
python .agents/skills/reel-editor/scripts/reel.py render reel_work/sample renders/sample.mp4
```

This creates a 12-second silent demonstration with fictional captions and a
placeholder presenter. Choose new work/output names when running it again;
existing projects and output files are preserved. For a standalone skill,
replace `.agents/skills/reel-editor` with its installed absolute path.

## Useful notes

- Hyperframes is pinned to **0.10.65**. Python uses only its standard library.
- Local rendering needs no API key or paid model. Dependency installation and
  first use of the browser or optional transcription model may need downloads.
- Fonts, GSAP, stickers, and templates are bundled locally. No CDN is needed for
  those assets. Other languages may require additional local fonts.
- Automatic skill discovery and media support depend on the agent. Editing speed
  depends on hardware, video length, and the agent's tools.
- Working media, renders, snapshots, dependencies, and Hyperframes history are
  ignored by Git. The lightweight source example is in `examples/sample-reel/`.
- For development, run `python -m unittest discover -s tests`. After composition
  changes, check the sample and inspect its snapshots before rendering.

Dependency notices are in
[THIRD_PARTY_NOTICES.md](.agents/skills/reel-editor/resources/THIRD_PARTY_NOTICES.md).
The project's own code, documentation, and templates are under the [MIT
License](LICENSE). Bundled fonts and GSAP retain their own licenses and notices.

## Contributing and publishing

See [CONTRIBUTING.md](CONTRIBUTING.md) for development checks and
[GITHUB_SETUP.md](GITHUB_SETUP.md) for repository name, description, topics,
creation settings, and push commands.

Build an installable skill archive with:

```sh
python scripts/package_skill.py
```

This writes `dist/reel-editor-skill-1.0.0.zip`, containing the `reel-editor/`
skill folder with instructions, scripts, local assets, manifests, and licenses.
Dependencies, personal media, caches, and test work are excluded. Extract it
into a supported agent's skill location, then run its `setup` command. The
archive builder is also available as `npm run package:skill`.

The GitHub workflow runs the regression suite on Linux and Windows with Python
3.10 and 3.12, and checks that the skill archive builds. The FFmpeg audio test
runs when FFmpeg/FFprobe are available; Linux CI installs them. Browser rendering
and ASR are separate local checks. Hosted CI results appear only after pushing.
