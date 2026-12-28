# HyperFrames Reel Implementation Patterns

Keep every composition compliant with `hyperframes check --json` (0 errors) using the Reel Style Sheet as the baseline. Adjust placement to the actual footage and platform safe zones.

## 1. Local Fonts & CSS Rules
In `index.html` and every sub-composition `<template><style>`:
- Keep the Reel Style Sheet CSS block verbatim.
- Also declare `@font-face` for `'Anton'`, `'Impact'` (mapped to `assets/fonts/anton.woff2` so HyperFrames lint does not flag fallback `'Impact'`), `'Instrument Serif'` (`italic`, `assets/fonts/instrument-serif-italic.woff2`), and `'Inter Tight'` (`500 700`, `assets/fonts/inter-tight.woff2`).
- Use `src="lib/gsap.min.js"` in `index.html` (no external CDN dependency).

## 2. Video Stage & Scrims (`index.html`)
- Put `<video id="main-video" class="clip" src="assets/source.mp4" data-start="0" data-duration="<DUR>" data-has-audio="true" data-track-index="0" playsinline></video>` inside an **untimed** `<div id="video-stage">` (`transform-origin: 50% 52%`).
- Include speech-timed punch-in zooms by default (`scale: 1` <-> `1.06–1.08`, `duration: 0.22`, `ease: "power2.out"`) on `#video-stage`. Choose emphasis/phrase boundaries from actual audio or timed words; ~4s is a pacing guide, not a fixed loop. Never animate `scale` on `.clip` `<video>` itself.
- Add `#top-scrim` (`top: 0`, height ~`680px`, subtle dark gradient) and `#bottom-scrim` (`bottom: 0`, height ~`760px`, `rgba(0,0,0,0.58)` behind the `y=1350px` caption band) with `data-layout-ignore` to help text contrast; verify the measured result against the actual footage.

## 3. Chapter Sub-Compositions (`compositions/ch*.html`)
- Keep `<= 3` `.clip` groups per graphic sub-composition file for readability.
- Each file wraps everything inside `<template> ... </template>`, uses `#root` (`position: absolute; inset: 0`), matches `data-composition-id` to its host in `index.html`, and ends `<script>` with `window.__timelines = window.__timelines || {}; window.__timelines["<id>"] = tl;`.
- Animate **children** of `.clip` wrappers, never `.clip` itself (`{ opacity: 0, scale: 0.85 }` -> `{ opacity: 1, scale: 1, duration: 0.18, ease: "power2.out" }`). Use `immediateRender: false` on exit tweens (`duration: 0.12`).
- Frame 0 thumbnail rule: at `t=0` of `ch1-hook`, start `.hook` visible (`fromTo` `scale: 0.9, opacity: 1` -> `scale: 1, opacity: 1`, `0.18s`) so frame 0 is never blank.
- Closing beat rule: keep the final `.callout`/card visible for `>= 2.0s` before `duration` ends (`craft` check).

### Choosing and placing motion cues

Before authoring, map key spoken phrases to zooms, caption entrances, progressive
list reveals, and relevant graphic entrances. Use available audio or timed
transcript evidence. Energy bars alone do not identify words or meaning.
The user should not need to request these motions separately.

Video-stage zoom cues use GLOBAL seconds in the main timeline. Chapter animation
cues use LOCAL seconds: subtract the host's start time from the spoken global
time. Keep all starts and animation ends within their composition's duration.
The silent demo's timestamps demonstrate the API, not speech synchronization;
replace them with cues from each real input.

For a punch-in, tween from the current scale to the chosen emphasis scale, then
return toward 1 at a later natural boundary. Use explicit initial values for the
first cue and deterministic timeline positions. Reduce motion if it would crop
the face or crowd another reveal. Check snapshots immediately before the cue,
mid-transition, and at the settled scale; verify spoken alignment using audio
playback or the timed transcript, since still frames cannot establish audio sync.

## 4. Captions (`compositions/captions.html`)
- Mount one host in `index.html` with `data-track-kind="captions"`, `data-track-index="2"`, `data-layout-allow-caption-zone`.
- Each caption beat (`1–4` words, sentence case, at most 1 `<span class="accent">`) has `<div id="cap-XX" class="clip" data-start="..." data-duration="..."><div id="cap-XX-txt" class="caption">...</div></div>`.
- Pop each `#cap-XX-txt` in over `0.18s` at `start`; unless it is the final beat at the end of the video, fade out over `0.08s` at `end - 0.08` and hard-hide with `tl.set(sel, { opacity: 0, visibility: "hidden" }, end)`.

## 5. Custom Proof Cards & Stickers (`assets/*.svg`)
- Prefer crisp local SVG graphics (`assets/*-proof.svg`, `assets/sticker-*.svg`) over Unicode country-flag emojis (which render as monochrome `US`/`CN` letters in Windows headless Chrome).
- Keep `.proof` cards at `top: 140px; left: 90px; max-width: 560px; max-height: 480px`, and pair with `.callout` beside them (`left: 685px`) when helpful—always verify via `measure_grid.png` that ALL top overlays end above the speaker's hair (`y < head_top - 60px`) and captions sit cleanly below the face/chin.

## Portable project and timing contract

This skill pins Hyperframes 0.10.65. Run `doctor` to locate the pinned CLI and
`setup` to install it inside the skill directory. No other skill is required.
The helper takes a work directory, not its nested `hf_app`.

`prep` creates normalized `hf_app/assets/source.mp4`, all fonts/GSAP/stickers, a
footage-only index, and inspection files. Author the edit after preparation.
`sample` creates the complete 12-second silent example from `resources/template`.
No generated asset path may point back to the skill or the original projects.

Every timed element needs data-start and data-duration. The root declares the
actual media duration and a 1080x1920 canvas. Chapter hosts point to local HTML
using data-composition-src and declare their global start/duration. Times inside
chapters are LOCAL: local 1.5 in a chapter starting at 4 appears at global 5.5.
Keep clip durations, GSAP cues, and caption intervals consistent.

Register a paused root timeline per composition. Do not pause a child timeline
manually added to another timeline. Use seekable GSAP cues rather than CSS
keyframes, timers, random values, current time, or network fetches.
Keep source sound on the video with data-has-audio=true and no muted attribute.
Silent inputs use muted and data-has-audio=false.

The silence/energy timeline does not recognize speech. Use actual audio inspection
or a timed transcript; see SKILL.md for the optional local ASR command.

After changes, run the full check and inspect contact sheets at meaningful times
before rendering. Review all warning categories, not just lint. Do not claim
quality checks succeeded when the browser was skipped. The first browser/ASR run
may download its runtime. Installed CLI docs: `docs compositions`, `docs gsap`,
`docs data-attributes`, and `docs troubleshooting`.

## Declarative plan alternative and static audit

Hand-authored projects remain fully supported. As an optional alternative, a
version 1 `edit-plan.json` can describe chapters, caption beats, and zooms; run
`plan init`, then edit and run `compile` to generate deterministic
`index.html`/`compositions/*.html` using this template's CSS and timeline
markers. The compiler records `.reel-generated.json` hashes and refuses to
overwrite user-edited files without `--force`. See
[edit-plan.md](edit-plan.md) for the schema/rules and audit finding codes.

Run `reel.py audit <work_dir>` on either compiled or hand-authored HTML before
`verify` to catch static issues: external or missing local assets, unsafe paths,
nondeterministic or network/timer JS, missing timeline targets, out-of-bounds
cues, host track overlaps, caption word count/case, and (with a transcript)
caption wording/timing mismatches. These checks complement, not replace, browser
verification and contact-sheet inspection. The audit's static checks are
intentionally deterministic and do not execute JavaScript.

When `faces.json` exists (from `prep --framing auto` or `faces`), both `audit`
and `verify` include an additive `geometry` section with protected face-box
clearance and zoom-safe checks. Plan geometry errors gate `verify` only when
`checked` is true; hand-authored CSS boxes and top graphics are approximate
warnings. See [face-framing.md](face-framing.md).
