# Starter tasks

Pick an [open starter issue](https://github.com/aliibtisam1001/reel-editor-skill/issues?q=is%3Aissue%20is%3Aopen%20label%3A%22good%20first%20issue%22)
and comment there to coordinate work. Check the issue's current status before
starting. Tasks #7, #8, #13, and #20-#22 are labeled `good first issue` and
`help wanted`, with `bug`, `documentation`, or `enhancement` labels for their scope.
The larger follow-ups #18 and #19 are labeled `enhancement` and `help wanted`;
they are listed separately below.

For a different idea, search
[existing issues](https://github.com/aliibtisam1001/reel-editor-skill/issues)
before opening a [feature or starter-task issue](https://github.com/aliibtisam1001/reel-editor-skill/issues/new?template=feature_request.md)
with your proposed scope. See [CONTRIBUTING.md](../CONTRIBUTING.md) for checks,
pull-request expectations, and rules for keeping the installed skill portable.

## Open starter tasks

### [#1 - Verify the released ZIP in Claude Code](https://github.com/aliibtisam1001/reel-editor-skill/issues/1)

Scope: one actual agent version and one operating system; no editor feature work.

Acceptance criteria:

- Follow the [compatibility checklist](AGENT_COMPATIBILITY.md) with the public ZIP in an independent workspace.
- Report automatic discovery and explicit `SKILL.md` loading separately.
- Run setup, doctor, and the bundled sample through verification and rendering.
- Report versions, evidence, limitations, and any workaround in the issue.

A spoken edit is useful extra coverage, but mark it untested if not performed.
An honest, reproducible failure report also completes this investigation.

### [#2 - Verify the released ZIP in Cursor](https://github.com/aliibtisam1001/reel-editor-skill/issues/2)

Scope: one actual Cursor version and one operating system.

Acceptance criteria:

- Record the installation directory and skill reload/discovery steps actually used.
- Test explicit instruction loading and the complete sample render workflow.
- Report results using the [compatibility checklist](AGENT_COMPATIBILITY.md), separating agent behavior from CLI-only checks.
- Propose a small README correction if documented steps differ from observed behavior.

### [#7 - Verify the released ZIP in GitHub Copilot for VS Code](https://github.com/aliibtisam1001/reel-editor-skill/issues/7)

Scope: one VS Code/Copilot agent-mode environment and one operating system.

Acceptance criteria:

- Install the public ZIP in a workspace independent of the original repository.
- Record VS Code/Copilot versions, OS, local/remote mode, prerequisites, skill version, and cache reuse.
- Record installation/reload steps and test automatic discovery separately from an explicit `SKILL.md` prompt.
- Run setup, doctor, sample, verify, and render; inspect the contact sheet and export.
- Post a [compatibility report](AGENT_COMPATIBILITY.md) with evidence and limitations. Suggest a README correction only if needed.

Mark speech inspection, transcription, and custom editing untested unless they
were actually performed. A reproducible partial result or failure is useful.

### [#8 - Document a tested Ubuntu standalone setup](https://github.com/aliibtisam1001/reel-editor-skill/issues/8)

Scope: one recorded Ubuntu version and architecture; documentation only.

Acceptance criteria:

- Record actual prerequisite installation commands and verify tool versions in a fresh terminal/session.
- Test the public ZIP outside a repository checkout using new work/output paths.
- Run setup, doctor, sample, verify, and render, noting any browser/system dependencies actually needed.
- Add `docs/LINUX.md` with tested commands and link it from the README prerequisite section.
- Link the evidence in a documentation PR and disclose local/VM/cloud mode, reused software/caches, and untested agent or speech capabilities.

Use the synthetic sample and keep generated media and dependencies out of Git.
Linux regression CI alone does not establish standalone browser-render coverage.

### [#13 - Verify v1.0.1 automatic skill discovery in other coding agents](https://github.com/aliibtisam1001/reel-editor-skill/issues/13)

Scope: test one actual non-Codex agent version on one operating system using the
[public v1.0.1 ZIP](https://github.com/aliibtisam1001/reel-editor-skill/releases/download/v1.0.1/reel-editor-skill-1.0.1.zip).
Standalone helper checks and relocation into a skill directory do not establish
that an agent discovers or activates the skill automatically.

Acceptance criteria:

- Install in an independent workspace using the host's supported installation/reload steps; link the official instructions used.
- Record the date, agent version/mode, OS, prerequisite versions, directory pattern, and any reused caches or existing browser.
- Test a fresh agent session before explicitly loading `SKILL.md`. Report skill listing, automatic activation, explicit skill invocation, and manual file loading separately.
- Run setup, doctor, sample, verify, and render through the agent; inspect the contact sheet/export and distinguish agent actions from direct terminal checks.
- Post reproducible results using the [compatibility checklist](AGENT_COMPATIBILITY.md), including failures, workarounds, and untested capabilities. Propose a documentation correction if needed.

Coordinate with the existing [Claude Code task (#1)](https://github.com/aliibtisam1001/reel-editor-skill/issues/1),
[Cursor task (#2)](https://github.com/aliibtisam1001/reel-editor-skill/issues/2), and
[Copilot task (#7)](https://github.com/aliibtisam1001/reel-editor-skill/issues/7),
and link existing reports rather than repeating an investigation. This is a
verification gap, not a confirmed discovery bug. One tested agent is a useful
first contribution; leave other agents and spoken editing unverified unless
actually tested.

### [#20 - Return validation findings for malformed closing-chapter cue times](https://github.com/aliibtisam1001/reel-editor-skill/issues/20)

Scope: a focused validation fix and regression tests; no plan-format changes.

Acceptance criteria:

- Reproduce the invalid final-chapter `card.at` value shown in the issue.
- Return actionable findings instead of an uncaught numeric-conversion exception.
- Validate cue structure and times before calculating the closing hold; retain real errors rather than coercing invalid input.
- Cover the affected heading, item, card, and callout paths while preserving valid-plan checks and compiler error reports.

Start in [plan_model.py](../.agents/skills/reel-editor/scripts/plan_model.py)
and [test_edit_plan.py](../tests/test_edit_plan.py). The minimal reproduction
needs no browser or media file when asset lookup is omitted.

### [#21 - Test compiler rollback after an interrupted file replacement](https://github.com/aliibtisam1001/reel-editor-skill/issues/21)

Scope: one focused data-preservation regression using the existing temporary
project fixtures and Python's standard library.

Acceptance criteria:

- Compile a valid project, then change its plan to update, add, and remove generated files.
- Simulate a one-time failure during final manifest replacement, allowing rollback to run normally.
- Assert that original HTML, removed compositions, and manifest bytes are restored, newly generated files are removed, and unrelated user files are untouched.
- Check staging cleanup and keep the test independent of browser, network, and media rendering on Windows/Linux Python 3.10/3.12.

Start in [compiler.py](../.agents/skills/reel-editor/scripts/compiler.py) and
[test_edit_plan.py](../tests/test_edit_plan.py). Assert restored file state rather
than exact internal call counts. Make a minimal implementation fix only if the
test reveals a rollback defect.

### [#22 - Add a complete portable declarative edit-plan example](https://github.com/aliibtisam1001/reel-editor-skill/issues/22)

Scope: one small, hand-authored JSON example and concise instructions, kept
inside the installable skill.

Acceptance criteria:

- Provide a valid 12-second fictional plan with safe chapter ids, complete coverage, short caption beats, a subtle zoom, and a readable closing hold.
- Link the example relatively from the [edit-plan guide](../.agents/skills/reel-editor/references/edit-plan.md), and check that both the file and link work in the packaged ZIP.
- Explain how to prepare matching synthetic input and run compile, audit, verify, and render; do not assume `sample` supplies the required `prep.json`.
- Test validation, compilation, and audit against a temporary project. Follow the contributing checks and report browser/render coverage honestly.

Keep captions explicitly fictional. Real edits need the actual prepared duration
and supplied or observed speech timings. Use no personal media or absolute paths.

## Larger follow-up tasks

These tasks extend the optional edit-plan workflow introduced in
[PR #17](https://github.com/aliibtisam1001/reel-editor-skill/pull/17). Both have
`help wanted` labels, but are broader than the starter tasks above.

### [#18 - Support plain-text SRT transcripts in plan init and audit](https://github.com/aliibtisam1001/reel-editor-skill/issues/18)

Scope: add `.srt` input to the existing transcript loader using the standard
library, retaining phrase-text and word-JSON compatibility.

Acceptance criteria:

- Parse cue indices, millisecond timestamp ranges, multiline plain-text cues, UTF-8 BOM, and LF/CRLF files.
- Preserve supplied wording and cue boundaries; identify estimated inner timings when splitting cues into shorter captions.
- Report malformed ranges, overlaps, and out-of-video bounds through existing findings.
- Add parser/integration regressions and a fictional example in the portable transcript guide.

Start in [transcript.py](../.agents/skills/reel-editor/scripts/transcript.py).
WebVTT, inline subtitle styling, ASR, and translation are outside this task.

### [#19 - Warn when planned cards or callouts overlap active captions](https://github.com/aliibtisam1001/reel-editor-skill/issues/19)

Scope: advisory checks for declarative plans, comparing estimated rectangles
only when the elements' visible time ranges overlap. Face data is not required.

Acceptance criteria:

- Report a stable warning code, element identities, overlapping time range, and useful position information.
- Test a collision, spatial separation, temporal separation, and a project without face data; touching time boundaries must not count as overlap.
- Preserve report fields, compact counts, exit behavior, and the five-key face-geometry section.
- Explain that estimated bounds cannot prove all rendered frames are clear, and keep visual review required.

Start in [audit.py](../.agents/skills/reel-editor/scripts/audit.py) and the layout
helpers in [plan_model.py](../.agents/skills/reel-editor/scripts/plan_model.py).
Automatic repositioning, stickers, and full browser/CSS/GSAP motion analysis are
outside this first pass.

## Completed starter tasks

| Issue | Delivered contribution | Merged PR |
| --- | --- | --- |
| [#3 - Tested macOS setup](https://github.com/aliibtisam1001/reel-editor-skill/issues/3) | [macOS guide](MACOS.md), with GitHub-hosted CLI-only test evidence and its limits | [#6](https://github.com/aliibtisam1001/reel-editor-skill/pull/6) |
| [#4 - Demo walkthrough](https://github.com/aliibtisam1001/reel-editor-skill/issues/4) | [Bundled silent-sample walkthrough](DEMO_WALKTHROUGH.md) | [#5](https://github.com/aliibtisam1001/reel-editor-skill/pull/5) |
| [#9 - Standalone paths with spaces and Unicode](https://github.com/aliibtisam1001/reel-editor-skill/issues/9) | [Archive regression test](../tests/test_reel.py) for installed/workspace paths with spaces and Unicode, with passing Windows/Linux Python 3.10/3.12 CI | [#14](https://github.com/aliibtisam1001/reel-editor-skill/pull/14) |
| [#10 - Supplied timed transcript guide](https://github.com/aliibtisam1001/reel-editor-skill/issues/10) | [Guide](../.agents/skills/reel-editor/references/timed-transcript.md) with a fictional transcript, prompt, timing checks, and visual-review guidance, linked from the installed skill | [#15](https://github.com/aliibtisam1001/reel-editor-skill/pull/15) |
| [#11 - Actionable doctor hints](https://github.com/aliibtisam1001/reel-editor-skill/issues/11) | Additive `next_steps` setup hints in the current source, documentation, and focused regression tests | [#12](https://github.com/aliibtisam1001/reel-editor-skill/pull/12) |

The macOS guide and demo walkthrough were submitted by
[ShashankS1011](https://github.com/ShashankS1011). The doctor enhancement was
submitted by [maxlongartist](https://github.com/maxlongartist). The spaces/Unicode
regression test and supplied timed transcript guide were submitted by
[sajjalf23](https://github.com/sajjalf23). Follow issue links for the latest status
and discussion.
