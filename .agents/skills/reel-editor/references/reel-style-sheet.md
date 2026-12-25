# Reel style sheet

For vertical talking-head videos. Canvas: 1080×1920, 30 fps. Audio: -14 LUFS.

Sizes and colours are matched by eye, and the fonts are close lookalikes.

## Colours
| Use | Hex |
|---|---|
| Hook, headers, highlights | `#FAFF00` |
| Accent word | `#F2D466` |
| Captions | `#FFFFFF` |
| Hook shadow | `#000000` |

## Type and placement
| Element | Font | Size | Position |
|---|---|---|---|
| Hook | Anton, capitals | 140 px | 190 px from top, centred |
| Caption | Inter Tight 600 | 62 px | 1350 px from top, centred |
| Accent word | Instrument Serif italic | 1.5× caption | inside the caption |
| Section header | Inter Tight 700 | 70 px | 240 px from top |
| List | Inter Tight 600 | 52 px | 200 px from top, left |
| Proof image | screenshot or meme | max 560×480 px | above the head |

## Editing rules
1. Open with a hook title and a few small emoji or cut-out stickers.
2. Show 1–4 words per caption beat, in sentence case.
3. Use at most one accent word per phrase.
4. Change something on screen about every 4 seconds.
5. Back up claims with a headline, job post or profile screenshot.
6. Number the sections ("#2 Who is Hiring?") and build lists one line at a time.
7. Keep text off the face.
8. Pop elements in over 0.18 s, with no long fades.

## Speech-driven motion is included by default

Apply zooms and animations on an ordinary reel-edit request; no separate motion
request is needed. Follow the speech: emphasize an important word or number with
a subtle punch-in, introduce a section at a topic change, and reveal a list item
as the speaker mentions it. Use 1.06-1.08x zooms with about 0.22s transitions and
return toward 1x between emphasis beats. Around four seconds is a pacing guide,
not a fixed timer. Favor fewer meaningful cues over repetitive zooming.

Pop caption phrases in as they begin, using at most one accent word per phrase.
Reveal cards and stickers only when relevant to what is being said. Keep the
hook visible from frame zero and allow the final message to settle. Honor a
user's request for static or minimal motion, and reduce zoom strength when face
clearance or available framing requires it.

## CSS
```css
/* REEL STYLE: talking head, 1080x1920, 30fps. Sizes and colours are matched by eye; fonts are lookalikes.
   EDIT RULES
   - Open on a .hook title with a few small emoji or cut-out stickers around it.
   - Captions: 1-4 words per beat, sentence case, one .accent word per phrase at most.
   - Change something on screen about every 4 s (cut, screenshot, meme, list).
   - Show proof (headline, job post, profile) in .proof above the head.
   - Section headers use .section ("#2 Who is Hiring?"); lists build one line at a time.
   - Keep text off the face. Audio: -14 LUFS. */
:root{
  --yellow:#faff00; --gold:#f2d466; --white:#fff; --ink:#000;
  --f-hook:'Anton',sans-serif; --f-body:'Inter Tight',Helvetica,sans-serif;
  --f-accent:'Instrument Serif',Georgia,serif;
  --shadow:0 3px 14px rgba(0,0,0,.45);
}
.reel{position:relative;width:1080px;height:1920px;overflow:hidden;color:var(--white);
  font-family:var(--f-body);text-align:center;letter-spacing:-.035em;line-height:1.05}
.reel>video{position:absolute;inset:0;width:100%;height:100%;object-fit:cover}
.hook,.caption,.section,.list,.callout,.proof{position:absolute;margin:0}
.hook{top:190px;left:80px;right:80px;font:140px/1 var(--f-hook);letter-spacing:0;
  text-transform:uppercase;color:var(--yellow);text-shadow:8px 8px 0 var(--ink)}
.caption{top:1350px;left:140px;right:140px;font-size:62px;font-weight:600;text-shadow:var(--shadow)}
.accent{font:italic 1.5em/.9 var(--f-accent);color:var(--gold);letter-spacing:-.02em}
.section{top:240px;left:60px;right:60px;font-size:70px;font-weight:700;color:var(--yellow);text-shadow:var(--shadow)}
.list{top:200px;left:110px;text-align:left;font-size:52px;font-weight:600;line-height:1.7;text-shadow:var(--shadow)}
.hl{color:var(--yellow)}
.big{font-size:88px;color:var(--yellow);font-weight:700}
.callout{font-size:44px;font-weight:600;text-shadow:var(--shadow)} /* set top/left per use */
.proof{top:140px;left:90px;max-width:560px;max-height:480px;box-shadow:0 8px 30px rgba(0,0,0,.25)}
/* motion: quick pop, no long fades */
/* Use seekable GSAP pop cues, as shown in resources/template/. */
```

## Layout and evidence notes

The original top-190/caption-1350 layout can trigger social safe-zone warnings.
Treat these positions as a baseline, not a guarantee for every platform or face.
Check the entire frame grid, punch-ins, and platform overlays. Move text, simplify
copy, or reframe the video as needed. Do not hide text from layout checks merely
to make a report pass. The example demonstrates upper graphics placed lower.

Use a real supplied screenshot or supported source for evidence. An authored
SVG summary is a designed card, not an official screenshot or verification.
Never reuse the old scholarship dates or funding claims for unrelated footage.
The sample card and captions are explicitly examples.

Fonts and GSAP are local. Retain their notices when distributing project source.
The bundled fonts cover Latin text; other writing systems may need additional
properly licensed local fonts.
