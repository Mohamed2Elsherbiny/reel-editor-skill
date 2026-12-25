---
name: Agent compatibility report
about: Share a successful, partial, or failed test in a coding agent.
title: "[Compatibility]: agent / OS / skill version"
---

Follow the checklist in `docs/AGENT_COMPATIBILITY.md`. Report only steps you
actually performed; use "Not tested" for everything else.

## Environment

- Test date:
- Coding agent, version, and mode (local / remote / cloud):
- OS and version:
- Skill release or commit:
- Installation source: public release ZIP / clone / copied skill
- Installation directory pattern (redact your username):
- Python, Node.js, npm, FFmpeg, and FFprobe versions:
- Speech access: direct audio inspection / supplied timed transcript / local ASR / unavailable

## Results

Replace each status with Passed, Failed, Partial, or Not tested.

| Check | Status | Evidence or limitation |
| --- | --- | --- |
| Clean installation independent of the original repository | Not tested | |
| Agent discovers the skill automatically | Not tested | |
| Agent follows an explicit SKILL.md prompt | Not tested | |
| Setup and doctor | Not tested | |
| Bundled sample creation, verification, and render | Not tested | |
| Agent inspects speech or uses a timed transcript | Not tested | |
| Agent authors accurate captions and speech-timed motion | Not tested | |
| Spoken edit verification and render | Not tested | |

## Reproduction and evidence

Include the installation/reload steps, exact prompt or commands, relevant output,
and any workaround. Redact private paths and transcript content. For a spoken
export, report dimensions, frame rate, and measured loudness when available.
Disclose synthetic fixtures and supplied transcripts.

## Before submitting

- [ ] I reported the agent/version I actually used and marked untested steps honestly.
- [ ] I distinguished automatic discovery, explicit instruction loading, and CLI-only checks.
- [ ] I removed secrets, private media, private transcripts, and identifying paths.
