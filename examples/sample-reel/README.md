# Sample reel source

A neutral 12-second HTML/SVG example, adapted from the existing reel projects.
No recorded speech, personal footage, cached history, or large media is included.
This folder is a reference source; fonts, GSAP, and stickers live in the skill's
resource bundle. Generate a complete runnable copy from the repository root:

```sh
python .agents/skills/reel-editor/scripts/reel.py sample reel_work/sample
python .agents/skills/reel-editor/scripts/reel.py verify reel_work/sample "0.2,2,4.5,7.5,10.5"
python .agents/skills/reel-editor/scripts/reel.py render reel_work/sample renders/sample.mp4
```

The installed skill also contains this example in `resources/template`, so the
skill works when copied without the repository. Keep these HTML/SVG source files
in sync when changing the canonical template. Demo captions are fictional and
must be replaced with the user's actual words when editing footage.
