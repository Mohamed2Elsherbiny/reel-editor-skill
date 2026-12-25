"""Build a standalone skill ZIP containing only distributable source/assets."""

import argparse
import json
import os
from pathlib import Path
import zipfile

ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / ".agents/skills/reel-editor"
ROOT_FILES = ("SKILL.md", "LICENSE", "package.json", "package-lock.json")
SOURCE_DIRS = ("scripts", "references", "resources")
EXCLUDED_DIRS = {"node_modules", "__pycache__", ".hyperframes", ".git"}


def source_files(skill):
    skill = Path(skill)
    paths = [skill / name for name in ROOT_FILES]
    for name in SOURCE_DIRS:
        directory = skill / name
        if not directory.is_dir():
            raise FileNotFoundError(f"Missing skill directory: {name}")
        for parent, dirs, files in os.walk(directory):
            dirs[:] = sorted(d for d in dirs if d not in EXCLUDED_DIRS)
            for filename in sorted(files):
                path = Path(parent) / filename
                if path.suffix not in (".pyc", ".log") and filename not in (".DS_Store", "Thumbs.db"):
                    if path.is_symlink():
                        raise ValueError(f"Package sources must not be symlinks: {path}")
                    paths.append(path)
    missing = [str(p.relative_to(skill)) for p in paths if not p.is_file()]
    if missing:
        raise FileNotFoundError("Incomplete skill: " + ", ".join(missing))
    return sorted(paths, key=lambda p: p.relative_to(skill).as_posix())


def build_archive(skill, output):
    skill, output = Path(skill), Path(output)
    files = source_files(skill)
    if output.resolve().is_relative_to(skill.resolve()):
        raise ValueError("Write release archives outside the installed skill folder.")
    output.parent.mkdir(parents=True, exist_ok=True)
    with zipfile.ZipFile(output, "w", compression=zipfile.ZIP_DEFLATED) as archive:
        for path in files:
            relative = Path("reel-editor") / path.relative_to(skill)
            # Stable ordering/timestamps keep repeated local builds identical.
            info = zipfile.ZipInfo(relative.as_posix(), date_time=(2026, 1, 1, 0, 0, 0))
            info.compress_type = zipfile.ZIP_DEFLATED
            info.external_attr = 0o100644 << 16
            data = path.read_bytes()
            if path.suffix.lower() in (".py", ".md", ".json", ".css", ".html", ".svg", ".js", ".txt") or path.name == "LICENSE":
                data = data.replace(b"\r\n", b"\n")
            archive.writestr(info, data)
    return output


def main():
    version = json.loads((SKILL / "package.json").read_text(encoding="utf-8"))["version"]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--output", type=Path, default=ROOT / "dist" / f"reel-editor-skill-{version}.zip")
    args = parser.parse_args()
    output = build_archive(SKILL, args.output)
    with zipfile.ZipFile(output) as archive:
        print(json.dumps({"archive": str(output.resolve()), "files": len(archive.namelist()),
                          "size_kb": round(output.stat().st_size / 1024, 1)}, indent=2))


if __name__ == "__main__":
    main()
