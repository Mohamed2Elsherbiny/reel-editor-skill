# Starter tasks

These four starter tasks are tracked as GitHub issues labeled `good first issue`.
Follow each issue link to check its current status and comment if you would like
to work on it. For a different idea, search
[existing issues](https://github.com/aliibtisam1001/reel-editor-skill/issues)
before opening a [feature or starter-task issue](https://github.com/aliibtisam1001/reel-editor-skill/issues/new?template=feature_request.md)
with your proposed scope.

## 1. [Verify the released ZIP in Claude Code](https://github.com/aliibtisam1001/reel-editor-skill/issues/1)

Scope: one agent version and one operating system; no editor feature work.

Acceptance criteria:

- Follow the [compatibility checklist](AGENT_COMPATIBILITY.md) with the public ZIP in an independent workspace.
- Report automatic discovery and explicit `SKILL.md` loading separately.
- Run setup, doctor, and the bundled sample through verification and rendering.
- File a compatibility report with versions, evidence, limitations, and any workaround.

A spoken edit is useful extra coverage, but mark it untested if not performed.
An honest failure report also completes this investigation.

## 2. [Verify the released ZIP in Cursor](https://github.com/aliibtisam1001/reel-editor-skill/issues/2)

Scope: repeat the same checklist for one Cursor version and one operating system.

Acceptance criteria:

- Record the installation directory and skill reload/discovery steps actually used.
- Test explicit instruction loading and the complete sample render workflow.
- File a compatibility report separating agent behavior from CLI-only checks.
- Propose a small README correction if the documented steps differ from observed behavior.

## 3. [Document a tested macOS setup](https://github.com/aliibtisam1001/reel-editor-skill/issues/3)

Scope: a short README addition; no installer or dependency changes.

Acceptance criteria:

- Record the macOS version and the actual installation commands used for the prerequisites.
- Check Python, Node.js/npm, FFmpeg, and FFprobe versions in a new terminal.
- Install the standalone ZIP and run doctor, sample, verify, and render.
- Open a documentation PR with concise commands and a linked compatibility report.

Do not claim a clean machine if existing software or caches were reused.

## 4. [Write a short demo walkthrough](https://github.com/aliibtisam1001/reel-editor-skill/issues/4)

Scope: a documentation page showing how to reproduce the included silent sample.

Acceptance criteria:

- Use the public ZIP and the bundled sample without personal media or a sibling project.
- Show the exact prompt/commands, expected files, and how to inspect the contact sheet/export.
- Identify the presenter and captions as fictional; explain that real speech editing needs media inspection or a timed transcript.
- Include actual timing/hardware only if measured, and keep generated videos/snapshots out of Git.

Optional shareable screenshots/video can be attached to the issue and linked in
the walkthrough. Use only material you have permission to share.

See [CONTRIBUTING.md](../CONTRIBUTING.md) for development checks and pull-request expectations.
