# Editing with a supplied timed transcript

Use this when the agent cannot listen to the video. The user supplies the spoken
words with start and end times, and the agent uses them to time captions, zooms,
and graphics.

The transcript is input for the agent to read. `reel.py` does not parse it, and
nothing here transcribes audio automatically. For the optional local
transcription command, see [SKILL.md](../SKILL.md).

## Example transcript

This example is fictional. It describes an imaginary 12-second video; do not
reuse its words or times in a real edit.

```text
start - end   phrase
 0.4 -  2.1   Three tips for growing tomatoes
 2.6 -  4.3   First, find a sunny spot
 4.3 -  6.5   Second, water them every morning
 7.0 -  9.2   Third, pick them when they're red
 9.6 - 11.5   Follow for more garden tips
```

Times are seconds from the start of the video file given to `prep`, where `0.0`
is the first frame. `prep` does not trim the video, so the same times apply to
the prepared footage. If the transcript was made from a longer or differently
cut version, correct its times first.

A gap between phrase timestamps means no words are annotated in that interval;
it does not by itself prove silence. Phrase times show when a whole phrase is
spoken, not when each word is.

## Example prompt

Replace the paths and paste in the real transcript:

```text
Read "<skill_dir>/SKILL.md" and follow its references to edit my video:
"<absolute-path-to-my-video.mov>"

You may not be able to hear the audio, so use this timed transcript. Times are
in seconds from the start of that video file:

<paste the timed transcript here>

Check the transcript against the prepared duration before editing. Write
accurate captions from it, and add zooms and animations timed to the phrases.

Keep the work in "<absolute-path-to-a-new-work-directory>" and save the final
MP4 to "<absolute-path-to-a-new-output.mp4>".
```

The agent still authors the captions, zooms, and graphics. The transcript
supplies only the words and their timing.

## Check the transcript before editing

Run `prep` first, then read `duration` from `<work_dir>/prep.json`. The agent
makes these checks itself; no `reel.py` command does them:

1. **Finite, non-negative times.** Every start and end is a finite number, and
   every start is `0` or later.
2. **Each phrase ends after it starts.**
3. **Phrases are in order and do not overlap.** Each one starts when the previous
   one ends, or later.
4. **Everything fits in the video.** The last end is no later than `duration`.

For example, these lines fail when `duration` is `12.0`:

| Line | Problem |
| --- | --- |
| `-0.5 - 1.2` | Starts before the video does |
| `4.0 - 3.0` | Ends before it starts |
| `2.6 - 4.3`, then `4.0 - 6.5` | The second phrase starts before the first ends |
| `9.6 - 12.8` | Ends after the video does |

If a check fails, show the user the line and ask for a correction. Do not guess
new times. Two people talking at once can be a real overlap, so ask about that
too. Passing these checks does not prove that the words or times match the
speech.

## Use the times in the edit

- Split long phrases into caption beats of 1-4 words, keeping the supplied
  wording. Beat times inside a phrase are estimates unless the transcript has
  word-level times.
- Use the transcript times directly in the main timeline. Inside a chapter,
  subtract the chapter's start time, as described in
  [composition patterns](hyperframes-patterns.md).
- Choose zooms and reveals from the meaning: list items, names, numbers, topic
  changes, and the closing message.

## What the transcript cannot tell you

Text and times do not show which words the speaker stressed, or their tone.
Do not claim to have heard emphasis.

A transcript also says nothing about the picture. Still inspect the frame grid,
run `verify`, and review the contact sheets for face overlap, readability, and
framing. Check that icons and cards do not cover the captions; `verify` can pass
even when they do. Still frames cannot confirm audio sync, so if the agent could
not listen to the result, say so and ask the user to play the final MP4.
