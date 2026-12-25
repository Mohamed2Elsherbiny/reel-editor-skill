# Contributing

Keep the installable skill self-contained in `.agents/skills/reel-editor/`.
Changes must work when that folder is copied into another agent's skill location.
The repository is named `reel-editor-skill`; the installed skill remains named
`reel-editor` so existing prompts and installation paths continue to work.

Use Python 3.10+ and Node.js 22.19+. Run `npm ci` for the pinned CLI, then:

```sh
python -m unittest discover -s tests -v
python scripts/package_skill.py
```

The tests use Python's standard library. One audio regression test uses FFmpeg
and FFprobe and is skipped when they are unavailable. GitHub Actions tests Linux
and Windows on Python 3.10 and 3.12; its Linux jobs install FFmpeg.

For changes to compositions, CSS, motion, or resource copying, generate a NEW
sample work directory, run the full check, inspect the contact sheets, and render
the result. See README.md for commands. Keep `examples/sample-reel/` synchronized
with `resources/template/`. Demo captions must remain explicitly fictional.

Do not commit recordings, transcripts, generated frames, renders, machine-specific
paths, dependencies, or Hyperframes history. Use ignored `reel_work/` and
`renders/` directories. Retain the root/skill MIT licenses and all third-party
notices. New bundled assets need clear provenance and redistribution terms.

Describe the user-visible behavior and validation in a pull request. For bug
reports, include OS, Python/Node/FFmpeg versions, the command used, and the error.
Use synthetic or public-shareable reproduction material rather than private video.
