# Publish Reel Editor Skill

## Recommended repository information

| Setting | Value |
| --- | --- |
| Repository name | `reel-editor-skill` |
| Display title | Reel Editor Skill |
| Description | Portable AI-agent skill for turning talking-head videos into captioned vertical reels with speech-timed zooms and animations. |
| Visibility | Public |
| Default branch | `main` |
| Project license | MIT; bundled third-party assets retain their own terms |
| Website | Leave blank until you have a demo or project page |
| First release tag | `v1.0.0` |
| First release title | Reel Editor Skill v1.0.0 |

Suggested topics (copy individually into GitHub's About settings):

```text
agent-skill ai-agents video-editing reels short-form-video hyperframes ffmpeg gsap captions python
```

The repository name identifies the project. The portable skill folder is still
named `reel-editor`, and users ask their agent to use the `reel-editor` skill.
Repository-name availability has not been checked for a particular owner.

## Create the empty GitHub repository

1. Open [GitHub's new repository page](https://github.com/new) and select the
   account or organization where you want to host this project.
2. Enter the name and description above and choose Public.
3. Leave the options to initialize README, `.gitignore`, and license OFF. These
   files already exist locally. Create the empty repository.

This follows GitHub's [instructions for adding an existing local repository](https://docs.github.com/en/migrations/importing-source-code/using-the-command-line-to-import-source-code/adding-locally-hosted-code-to-github).

## Push the prepared local repository

Open a terminal in this local `reel-editor` folder. Replace `YOUR-USERNAME` with
the owner selected above (which may be an organization):

```sh
git status
git log -1 --oneline
git remote add origin https://github.com/YOUR-USERNAME/reel-editor-skill.git
git remote -v
git push -u origin main
```

An initial local commit is prepared with this package; no remote or push is
performed by these preparation instructions. If starting again from an
uncommitted ZIP copy, run `git init -b main`, `git add .`, and
`git commit -m "Initial release of Reel Editor Skill"` first.

Authenticate through Git's normal GitHub sign-in flow if prompted. Do not put
access tokens in repository files or remote URLs. If `origin` already exists,
inspect `git remote -v` before changing it. After publishing, replace the
`YOUR-USERNAME` placeholder in README.md with the actual owner.

## Set up the project page

In the repository's About settings, paste the description and topics above.
Keep Issues enabled for feedback. The included Tests workflow runs after the
first push; its hosted results have not run while the repository is local.
Local browser/render checks are documented in README.md and CONTRIBUTING.md.

## Optional first release

Build the standalone skill archive locally:

```sh
python scripts/package_skill.py
```

Create a GitHub release tagged `v1.0.0` from `main`, titled
**Reel Editor Skill v1.0.0**, and attach `dist/reel-editor-skill-1.0.0.zip`.
The archive contains one `reel-editor/` skill folder and excludes dependencies,
private footage, working files, and caches.

Suggested release notes:

> First release of the portable Reel Editor skill. Includes speech-timed zoom
> and animation guidance, short accented captions, local fonts and stickers,
> HDR preparation, stereo loudness normalization, browser checks, and MP4 export.
> Requires a coding agent with local execution/media access, Python 3.10+,
> Node.js 22.19+, and FFmpeg/FFprobe. The agent authors the edit; the Python
> helper handles preparation, checking, and rendering.
