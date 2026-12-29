# Spoken-edit eval harness

This repository-level harness produces a reproducible synthetic spoken clip and
scores a declarative edit plan against it. It lives outside the installable
skill folder and is not included in packaged skill archives.

The harness is local and deterministic: it uses `espeak-ng` for speech,
`ffmpeg`/`ffprobe` for media and validation, and the skill's `prep`, `plan`,
`compile`, and `audit` code without network calls, paid APIs, or LLM calls.

## Requirements

- Python 3.10+
- `ffmpeg` and `ffprobe` on `PATH`
- `espeak-ng` on `PATH` (Linux: `sudo apt-get install -y espeak-ng`)

The bundled `evals/fixtures/spoken_tips.json` fixture also supplies a synthetic
subject box as `face_boxes.json`, so the run exercises geometry checks without
an OpenCV installation. CI installs `espeak-ng` on Linux; the offline
end-to-end eval test is skipped where the tools are unavailable, while the pure
metric and negative-control tests always run.

## Run the reference edit

From the repository root:

```sh
python evals/run_eval.py --out evals/.runs/spoken-tips
```

Each run builds fresh fixture files under `<out>/fixture/`:

- `source.mp4` and `transcript.txt` (phrase-format timings measured from the
  synthesized audio)
- `face_boxes.json` (normalized samples for the drawn subject box)
- `fixture.json` (fixture metadata and measured phrase intervals)

The runner prepares a temporary work directory, generates a reference
`edit-plan.json` from the fixture definition and measured speech, compiles it,
audits it with the transcript, and scores the result. Reports are written to
`<out>/eval-report.json` and `<out>/eval-report.md`. Without `--keep-work` the
temporary work directory is removed after scoring; fixture files and reports
remain for inspection.

The command prints a compact JSON summary and exits nonzero when any quality
gate fails.

## Score a candidate plan

Use `--candidate-plan` to score an alternative plan against the same fixture and
reference:

```sh
python evals/run_eval.py --out evals/.runs/candidate \
  --candidate-plan path/to/edit-plan.json
```

Candidate plans are still run through plan validation, compilation, and auditing
when possible, so schema or pipeline failures appear in the report even if the
pure plan metrics would otherwise score well. The report's `candidate` field
records the supplied path.

## Metrics

- **`caption_fidelity` / `word_error_rate`**: normalized word-level edit
  distance between the candidate's captions and the fixture transcript;
  `caption_fidelity = 1 - word_error_rate`. Gate: fidelity ≥ 0.98.
- **`caption_timing_match` / `caption_timing_mae_s`**: per-beat text and
  start/end timing compared with the reference plan at a 0.35s tolerance. Gate:
  match ≥ 0.98 and MAE ≤ 0.35s.
- **`motion_score` / `motion_pacing` / `max_static_hold_s`**: score for paced
  reveals, caption starts, zoom cues, and static holds; long static intervals
  lower pacing, and too few reveals/zooms lower the motion score. Gate: motion
  score ≥ 0.85.
- **Caption and plan quality gates**: `captions_present`,
  `caption_length_ok` (1–4 words per beat), `closing_hold_ok` (≥ 2.0s closing
  hold when duration ≥ 2s), `zoom_style_ok` (1.0 < scale ≤ 1.08, return/overlap
  limits), `chapter_timeline_ok`, and `plan_validation_ok`.
- **Pipeline gates**: `compile_ok`, `audit_ok`, and, for fixtures with a subject
  box, `geometry_ok` (geometry checked with zero errors; warnings are reported
  but do not fail the gate).

`overall_score` combines caption fidelity (40%), timing (30%), and motion (30%).
The JSON report also includes plan errors/warnings, pipeline errors, audit
counts, geometry findings, and artifact paths.

## Files

- `fixtures/spoken_tips.json`: synthetic fixture definition (voice, timing,
  drawn subject box, reference chapter/caption/zoom structure).
- `build_fixture.py`: builds `source.mp4`, `transcript.txt`, `face_boxes.json`,
  and `fixture.json` with `espeak-ng` + `ffmpeg`.
- `reference_plan.py`: turns fixture structure plus measured phrase intervals
  into the reference v1 edit plan.
- `run_eval.py`: orchestrates the pipeline, computes metrics and gates, and
  writes JSON/Markdown reports.
- Negative-control tests in `tests/test_evals.py` verify wrong words, shifted
  timings, long/missing captions, short closing holds, bad zooms, and slow pacing
  fail their intended gates.

Generated runs under `evals/.runs/` are ignored by Git.
