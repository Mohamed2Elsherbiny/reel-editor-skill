"""Deterministic HTML/GSAP compiler for edit-plan.json."""

import hashlib
import html as html_lib
import json
import os
from pathlib import Path
import re
import stat
import tempfile

import framing
from plan_model import (
    PLAN_FILE, PREP_FILE, POP_DURATION, RETURN_DURATION, STYLE_MAX_ZOOM,
    validate_plan, is_number,
)

SKILL_ROOT = Path(__file__).resolve().parent.parent
RESOURCES_DIR = SKILL_ROOT / "resources"
MANIFEST_FILE = ".reel-generated.json"
REPORT_FILE = "compile-report.json"
CAPTION_OVERRIDE_CSS = ".caption{top:1130px;left:100px;right:270px;font-size:52px}"
SCENE_BASE_CSS = (
    "*{box-sizing:border-box}#root{position:absolute;inset:0;color:#fff;"
    "font-family:var(--f-body);text-align:center;letter-spacing:-.035em;line-height:1.05}"
    ".clip{position:absolute;inset:0}"
)


def _num(value):
    text = f"{float(value):.6f}".rstrip("0").rstrip(".")
    if text in ("-0", ""):
        return "0"
    return text


def _sha256(data):
    return hashlib.sha256(data).hexdigest()


def _escape_text(text, accent=None, accent_class="accent", allow_break=False):
    def esc(part):
        out = html_lib.escape(part, quote=True)
        return out.replace("\n", "<br>") if allow_break else out

    if accent:
        index = text.find(accent)
        if index >= 0:
            before, match, after = text[:index], text[index:index + len(accent)], text[index + len(accent):]
            return (esc(before) + f'<span class="{accent_class}">' + esc(match) + "</span>" + esc(after))
    return esc(text)


def _template_base_css():
    template = (RESOURCES_DIR / "template" / "compositions" / "captions.html").read_text(encoding="utf-8")
    match = re.search(r"<template><style>(.*?)</style>", template, flags=re.S)
    if not match:
        raise RuntimeError("Bundled template composition is missing its <style> block.")
    base = match.group(1).split("*{box-sizing:border-box}")[0]
    return base


def _composition_css(extra):
    return _template_base_css() + SCENE_BASE_CSS + extra


def _composition_wrap(css, markup, script):
    return (
        f"<template><style>{css}</style>\n{markup}\n<script>\n{script}</script></template>\n"
    )


def _timeline_footer(key, attribute=False):
    if key == "main":
        return "window.__timelines=window.__timelines||{};window.__timelines.main=tl;\n"
    return f'window.__timelines=window.__timelines||{{}};window.__timelines[{json.dumps(key)}]=tl;\n'


def render_captions_html(plan):
    duration = float(plan["duration"])
    beats = plan.get("captions", [])
    groups = []
    cues = []
    for index, beat in enumerate(beats, 1):
        start, end = float(beat["start"]), float(beat["end"])
        beat_dur = end - start
        text = _escape_text(beat["text"], beat.get("accent"))
        groups.append(
            f'<div id="cap-{index:02d}" class="clip" data-start="{_num(start)}" data-duration="{_num(beat_dur)}">'
            f'<div id="cap-{index:02d}-txt" class="caption">{text}</div></div>'
        )
        target = f"#cap-{index:02d}-txt"
        cues.append(
            f"tl.fromTo({json.dumps(target)},{{scale:.85,opacity:0}},"
            f"{{scale:1,opacity:1,duration:{_num(POP_DURATION)},ease:\"power2.out\"}},{_num(start)});"
        )
        if end < duration - 1e-6:
            fade_duration = min(0.08, max(0.0, beat_dur))
            if fade_duration > 1e-6:
                fade_at = max(start, end - fade_duration)
                cues.append(
                    f"tl.to({json.dumps(target)},{{opacity:0,duration:{_num(fade_duration)},immediateRender:false}},{_num(fade_at)});"
                )
            cues.append(
                f"tl.set({json.dumps(target)},{{opacity:0,visibility:\"hidden\"}},{_num(end)});"
            )
    script = "const tl=gsap.timeline({paused:true});\n"
    if cues:
        script += "\n".join(cues) + "\n"
    script += _timeline_footer("captions")
    markup = (
        '<div id="root" data-composition-id="captions" data-width="1080" data-height="1920">\n'
        + "\n".join(groups) + ("\n" if groups else "") + "</div>"
    )
    return _composition_wrap(_composition_css(CAPTION_OVERRIDE_CSS), markup, script)


def _chapter_markup_and_cues(chapter, index, total, duration_plan):
    cid = chapter["id"]
    kind = chapter["kind"]
    dur = float(chapter["duration"])
    heading_at = float(chapter.get("heading_at", 0.0) or 0.0)
    groups = []
    cues = []
    targets = []
    overrides = []

    if kind == "hook":
        title_html = _escape_text(chapter["title"], chapter.get("accent"), allow_break=True)
        groups.append(
            f'<div id="{cid}-group-1" class="clip" data-start="0" data-duration="{_num(dur)}">'
            f'<h1 id="{cid}-title" class="hook">{title_html}</h1></div>'
        )
        target = f"#{cid}-title"
        targets.append(target)
        cues.append(
            f"tl.fromTo({json.dumps(target)},{{scale:.9,opacity:1}},"
            f"{{scale:1,opacity:1,duration:{_num(POP_DURATION)},ease:\"power2.out\"}},0);"
        )
        overrides.append(f"#{cid}-title{{top:360px;font-size:130px}}")
    else:
        heading_html = _escape_text(chapter["heading"], chapter.get("accent"))
        groups.append(
            f'<div id="{cid}-group-1" class="clip" data-start="{_num(heading_at)}" '
            f'data-duration="{_num(dur - heading_at)}">'
            f'<h2 id="{cid}-heading" class="section">{heading_html}</h2></div>'
        )
        target = f"#{cid}-heading"
        targets.append(target)
        cues.append(
            f"tl.fromTo({json.dumps(target)},{{scale:.85,opacity:0}},"
            f"{{scale:1,opacity:1,duration:{_num(POP_DURATION)},ease:\"power2.out\"}},{_num(heading_at)});"
        )
        overrides.append(f"#{cid}-heading{{top:320px;font-size:64px}}")

    stickers = chapter.get("stickers") or []
    if stickers:
        min_at = min(float(s.get("at", 0.0) or 0.0) for s in stickers)
        images = []
        for sindex, sticker in enumerate(stickers, 1):
            sid = f"{cid}-sticker-{sindex}"
            images.append(
                f'<img id="{sid}" src="assets/{html_lib.escape(sticker["src"], quote=True)}" alt="" '
                f'style="position:absolute;left:{_num(sticker["left"])}px;top:{_num(sticker["top"])}px;'
                f'width:{_num(sticker["width"])}px;height:{_num(sticker["height"])}px">'
            )
            target = f"#{sid}"
            targets.append(target)
            at = float(sticker.get("at", 0.0) or 0.0)
            cues.append(
                f"tl.fromTo({json.dumps(target)},{{scale:.7,opacity:0}},"
                f"{{scale:1,opacity:1,duration:{_num(POP_DURATION)},ease:\"power2.out\"}},{_num(at)});"
            )
        groups.append(
            f'<div id="{cid}-group-2" class="clip" data-start="{_num(min_at)}" '
            f'data-duration="{_num(dur - min_at)}" data-layout-ignore>\n' + "\n".join(images) + "\n</div>"
        )

    if kind == "list":
        items = chapter["items"]
        min_at = min(float(item["at"]) for item in items)
        rows = []
        for iindex, item in enumerate(items, 1):
            text_html = _escape_text(item["text"], item.get("highlight"), accent_class="hl")
            rows.append(f'<div id="{cid}-item-{iindex}">{text_html}</div>')
            target = f"#{cid}-item-{iindex}"
            targets.append(target)
            at = float(item["at"])
            cues.append(
                f"tl.fromTo({json.dumps(target)},{{scale:.85,opacity:0}},"
                f"{{scale:1,opacity:1,duration:{_num(POP_DURATION)},ease:\"power2.out\"}},{_num(at)});"
            )
        groups.append(
            f'<div id="{cid}-group-2" class="clip" data-start="{_num(min_at)}" data-duration="{_num(dur - min_at)}">'
            f'<div id="{cid}-list" class="list">' + "".join(rows) + "</div></div>"
        )
        overrides.append(
            f"#{cid}-heading{{top:320px;font-size:64px}}"
            f"#{cid}-list{{top:440px;left:170px;right:180px;font-size:50px}}"
        )

    card = chapter.get("card")
    if card:
        at = float(card.get("at", 0.0) or 0.0)
        alt = html_lib.escape(card.get("alt", "Supporting card"), quote=True)
        groups.append(
            f'<div id="{cid}-group-card" class="clip" data-start="{_num(at)}" data-duration="{_num(dur - at)}">'
            f'<img id="{cid}-card" class="proof" src="assets/{html_lib.escape(card["src"], quote=True)}" alt="{alt}"></div>'
        )
        target = f"#{cid}-card"
        targets.append(target)
        cues.append(
            f"tl.fromTo({json.dumps(target)},{{scale:.85,opacity:0}},"
            f"{{scale:1,opacity:1,duration:{_num(POP_DURATION)},ease:\"power2.out\"}},{_num(at)});"
        )
        overrides.append(
            f"#{cid}-card{{left:{_num(card['left'])}px;top:{_num(card['top'])}px;"
            f"width:{_num(card['width'])}px;height:{_num(card['height'])}px}}"
        )

    callout = chapter.get("callout")
    if callout:
        at = float(callout.get("at", 0.0) or 0.0)
        width = float(callout.get("width", 360.0))
        text_html = _escape_text(callout["text"], callout.get("accent"))
        groups.append(
            f'<div id="{cid}-group-callout" class="clip" data-start="{_num(at)}" data-duration="{_num(dur - at)}">'
            f'<div id="{cid}-callout" class="callout" style="left:{_num(callout["left"])}px;'
            f'top:{_num(callout["top"])}px;width:{_num(width)}px">{text_html}</div></div>'
        )
        target = f"#{cid}-callout"
        targets.append(target)
        cues.append(
            f"tl.fromTo({json.dumps(target)},{{scale:.85,opacity:0}},"
            f"{{scale:1,opacity:1,duration:{_num(POP_DURATION)},ease:\"power2.out\"}},{_num(at)});"
        )

    if index < total - 1 and targets and dur >= 0.12:
        targets_js = json.dumps(targets)
        cues.append(
            f"tl.to({targets_js},{{opacity:0,duration:.12,immediateRender:false}},{_num(dur - 0.12)});"
        )

    script = "const tl=gsap.timeline({paused:true});\n" + "\n".join(cues) + "\n" + _timeline_footer(cid)
    markup = (
        f'<div id="root" data-composition-id="{cid}" data-width="1080" data-height="1920">\n'
        + "\n".join(groups) + "\n</div>"
    )
    return _composition_wrap(_composition_css("".join(overrides)), markup, script)


def render_index_html(plan, prep):
    duration = float(plan["duration"])
    has_audio = bool(prep.get("has_audio", False))
    template = (RESOURCES_DIR / "template" / "index.html").read_text(encoding="utf-8")
    if "<!-- FOOTAGE START -->" not in template or "<!-- DEMO START -->" not in template:
        raise RuntimeError("Bundled index template is missing expected insertion markers.")
    html = re.sub(
        r'(<div id="root"[^>]*data-duration=")[^"]+(")',
        lambda m: m.group(1) + _num(duration) + m.group(2),
        template, count=1,
    )
    video = (
        f'<video id="main-video" class="clip" src="assets/source.mp4" data-start="0" '
        f'data-duration="{_num(duration)}" data-has-audio="{str(has_audio).lower()}" '
        f'data-track-index="0" playsinline' + ("" if has_audio else " muted") + "></video>"
    )
    html = re.sub(r"<!-- FOOTAGE START -->.*?<!-- FOOTAGE END -->", lambda m: video, html, flags=re.S)
    hosts = []
    for chapter in plan["chapters"]:
        cid = chapter["id"]
        hosts.append(
            f'<div id="{cid}" data-composition-id="{cid}" data-composition-src="compositions/{cid}.html" '
            f'data-start="{_num(chapter["start"])}" data-duration="{_num(chapter["duration"])}" '
            f'data-track-index="1" data-width="1080" data-height="1920" '
            f'style="position:absolute;inset:0;z-index:3"></div>'
        )
    hosts.append(
        f'<div id="captions" data-track-kind="captions" data-composition-id="captions" '
        f'data-composition-src="compositions/captions.html" data-start="0" data-duration="{_num(duration)}" '
        f'data-track-index="2" data-layout-allow-caption-zone data-width="1080" data-height="1920" '
        f'style="position:absolute;inset:0;z-index:4"></div>'
    )
    html = re.sub(r"<!-- DEMO START -->.*?<!-- DEMO END -->", lambda m: "\n".join(hosts), html, flags=re.S)
    script_lines = ["const tl=gsap.timeline({paused:true});"]
    for zoom in sorted(plan.get("zooms", []), key=lambda z: float(z["start"])):
        start = float(zoom["start"])
        scale = float(zoom["scale"])
        script_lines.append(
            f"tl.fromTo('#video-stage',{{scale:1}},{{scale:{_num(scale)},duration:{_num(RETURN_DURATION)},"
            f"ease:'power2.out'}},{_num(start)});"
        )
        end = zoom.get("end")
        if end is not None and float(end) < duration - 1e-6:
            script_lines.append(
                f"tl.to('#video-stage',{{scale:1,duration:{_num(RETURN_DURATION)},ease:'power2.out'}},{_num(end)});"
            )
    script_lines.append("window.__timelines=window.__timelines||{};window.__timelines.main=tl;")
    script = "<script>\n" + "\n".join(script_lines) + "\n</script>"
    html, count = re.subn(r"<script>\s*const tl=.*?</script>", lambda m: script, html, count=1, flags=re.S)
    if count != 1:
        raise RuntimeError("Bundled index template is missing its inline timeline script.")
    return html


def render_plan(plan, prep):
    files = {"compositions/captions.html": render_captions_html(plan)}
    chapters = plan["chapters"]
    for index, chapter in enumerate(chapters):
        files[f"compositions/{chapter['id']}.html"] = _chapter_markup_and_cues(chapter, index, len(chapters), float(plan["duration"]))
    files["index.html"] = render_index_html(plan, prep)
    return files


def _fail_report(work_dir, report_base, code, message, exc_type=ValueError):
    report = dict(report_base)
    report.update({
        "ok": False,
        "errors": [{"code": code, "severity": "error", "message": message}],
    })
    report_path = Path(work_dir) / REPORT_FILE
    framing.write_json_atomic(report_path, report)
    error = exc_type(message)
    setattr(error, "report_path", str(report_path))
    raise error


def _is_link(path):
    try:
        info = path.lstat()
    except FileNotFoundError:
        return False
    return stat.S_ISLNK(info.st_mode) or bool(
        getattr(info, "st_file_attributes", 0) & getattr(stat, "FILE_ATTRIBUTE_REPARSE_POINT", 0)
    )


def _generated_target(hf_app, relative):
    """Accept only compiler-owned HTML paths, without links or directory escapes."""
    if not isinstance(relative, str) or not re.fullmatch(
        r"index\.html|compositions/[a-z][a-z0-9]*(?:-[a-z0-9]+)*\.html", relative
    ):
        raise ValueError(f"Invalid generated-file path: {relative!r}")
    if relative != "index.html" and len(Path(relative).stem) > 48:
        raise ValueError(f"Invalid generated-file path: {relative!r}")
    target = hf_app
    for part in (None, *relative.split("/")):
        if part is not None:
            target = target / part
        if _is_link(target):
            raise ValueError(f"Generated-file path must not use a link or junction: {target}")
    if not target.resolve().is_relative_to(hf_app.resolve()):
        raise ValueError(f"Generated-file path escapes hf_app: {relative!r}")
    return target


def _load_manifest(path, hf_app):
    if _is_link(path):
        raise ValueError(f"Generated-file manifest must not be a link or junction: {path}")
    if not path.is_file():
        return None
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except ValueError as exc:
        raise ValueError(f"Generated-file manifest is not valid JSON: {path}: {exc}") from exc
    if not isinstance(data, dict) or not isinstance(data.get("files"), dict):
        raise ValueError(f"Generated-file manifest has an invalid shape: {path}")
    for relative, digest in data["files"].items():
        _generated_target(hf_app, relative)
        if not isinstance(digest, str) or not re.fullmatch(r"[0-9a-f]{64}", digest):
            raise ValueError(f"Invalid generated-file hash for {relative!r}")
    return data


def compile_project(work_dir, force=False):
    work_dir = Path(work_dir).expanduser().resolve()
    hf_app = work_dir / "hf_app"
    report_base = {
        "ok": False,
        "work_dir": str(work_dir),
        "hf_app": str(hf_app),
        "duration": None,
        "plan_path": str(work_dir / PLAN_FILE),
        "manifest_path": str(work_dir / MANIFEST_FILE),
        "generated": [],
        "written": [],
        "unchanged": [],
        "removed": [],
        "errors": [],
        "warnings": [],
    }
    plan_path = work_dir / PLAN_FILE
    if not plan_path.is_file():
        _fail_report(work_dir, report_base, "plan_missing",
                     f"Missing {PLAN_FILE}; run plan init and edit it first.", FileNotFoundError)
    prep_path = work_dir / PREP_FILE
    if not prep_path.is_file():
        _fail_report(work_dir, report_base, "prep_missing",
                     f"Missing {PREP_FILE}; run prep first.", FileNotFoundError)
    if not hf_app.is_dir():
        _fail_report(work_dir, report_base, "project_missing",
                     f"Missing hf_app directory; run prep first.", FileNotFoundError)
    try:
        plan = json.loads(plan_path.read_text(encoding="utf-8"))
    except ValueError as exc:
        _fail_report(work_dir, report_base, "plan_invalid_json", f"Plan is not valid JSON: {exc}")
    try:
        prep = json.loads(prep_path.read_text(encoding="utf-8"))
    except ValueError as exc:
        _fail_report(work_dir, report_base, "prep_invalid_json", f"prep.json is not valid JSON: {exc}")
    prep_duration = prep.get("duration")
    if not is_number(prep_duration) or prep_duration <= 0:
        _fail_report(work_dir, report_base, "prep_invalid", "prep.json has no finite positive duration.")
    report_base["duration"] = round(float(prep_duration), 6)
    assets_dir = hf_app / "assets"
    faces_doc = None
    try:
        faces_doc = framing.load_faces_document(work_dir / "faces.json")
    except ValueError as exc:
        report_base["warnings"] = [{"code": "faces_invalid", "severity": "warning", "message": str(exc)}]
    safe_zoom_max = None
    if faces_doc and faces_doc.get("summary", {}).get("has_faces"):
        safe_zoom_max = faces_doc.get("summary", {}).get("safe_zoom_max")
    findings = validate_plan(plan, prep_duration=prep_duration, assets_dir=assets_dir,
                             safe_zoom_max=safe_zoom_max)
    errors = [item for item in findings if item["severity"] == "error"]
    warnings = [item for item in findings if item["severity"] == "warning"]
    report_base["warnings"] = warnings
    if errors:
        report_base["errors"] = errors
        report_path = work_dir / REPORT_FILE
        framing.write_json_atomic(report_path, report_base)
        details = "; ".join(item["message"] for item in errors[:4])
        exc = ValueError(f"Invalid {PLAN_FILE}: {details}")
        setattr(exc, "report_path", str(report_path))
        raise exc

    files = render_plan(plan, prep)
    new_bytes = {relative: content.encode("utf-8") for relative, content in files.items()}
    new_hashes = {relative: _sha256(data) for relative, data in new_bytes.items()}
    manifest_path = work_dir / MANIFEST_FILE
    try:
        old_manifest = _load_manifest(manifest_path, hf_app)
    except ValueError as exc:
        _fail_report(work_dir, report_base, "manifest_invalid", str(exc))
    old_files = old_manifest["files"] if old_manifest else {}
    try:
        targets = {relative: _generated_target(hf_app, relative)
                   for relative in set(new_bytes) | set(old_files)}
    except ValueError as exc:
        _fail_report(work_dir, report_base, "generated_path_invalid", str(exc))
    plan_bytes = plan_path.read_bytes()
    manifest = {
        "version": 1,
        "plan_sha256": _sha256(plan_bytes),
        "files": new_hashes,
    }
    manifest_bytes = (json.dumps(manifest, indent=2, sort_keys=True) + "\n").encode("utf-8")

    # Overwrite protection must be decided before anything is replaced on disk.
    refusals = []
    stale = []
    starter_hash = prep.get("starter_index_sha256") if isinstance(prep, dict) else None
    for relative in sorted(new_bytes):
        target = targets[relative]
        if not target.exists():
            continue
        if force:
            continue
        if old_manifest is None:
            if relative == "index.html":
                current = target.read_bytes()
                current_hash = _sha256(current)
                looks_like_starter = (
                    (starter_hash and current_hash == starter_hash)
                    or (b"<!-- Add authored chapter and caption hosts here. -->" in current)
                )
                if not looks_like_starter:
                    refusals.append(relative)
            else:
                refusals.append(relative)
        elif relative not in old_files:
            refusals.append(relative)
        elif _sha256(target.read_bytes()) != old_files[relative]:
            refusals.append(relative)
    for relative in sorted(old_files):
        if relative in new_bytes:
            continue
        target = targets[relative]
        if not target.exists():
            continue
        if old_manifest is not None and _sha256(target.read_bytes()) != old_files[relative]:
            refusals.append(relative)
        else:
            stale.append(relative)
    if refusals:
        message = (
            "Refusing to overwrite generated file(s) modified since the last compile: "
            + ", ".join(refusals) + ". Use --force to replace them."
        )
        report_base["conflicts"] = refusals
        _fail_report(work_dir, report_base, "compile_overwrite_refused", message, FileExistsError)

    written = []
    unchanged = []
    for relative in sorted(new_bytes):
        target = targets[relative]
        if target.is_file() and target.read_bytes() == new_bytes[relative]:
            unchanged.append(relative)
        else:
            written.append(relative)

    # Stage every generated file and the manifest outside hf_app, then apply
    # with byte snapshots so a mid-apply failure can restore the previous tree.
    staging = Path(tempfile.mkdtemp(prefix=".compile-stage-", dir=str(work_dir)))
    affected = sorted(set(new_bytes) | set(stale) | {MANIFEST_FILE})
    snapshots = {}
    try:
        for relative, data in new_bytes.items():
            staged = staging / relative
            staged.parent.mkdir(parents=True, exist_ok=True)
            staged.write_bytes(data)
        staged_manifest = staging / MANIFEST_FILE
        staged_manifest.write_bytes(manifest_bytes)
        manifest_target = work_dir / MANIFEST_FILE
        for relative in affected:
            path = targets[relative] if relative != MANIFEST_FILE else manifest_target
            snapshots[relative] = path.read_bytes() if path.is_file() else None
        try:
            for relative in written:
                target = targets[relative]
                target.parent.mkdir(parents=True, exist_ok=True)
                os.replace(staging / relative, target)
            for relative in stale:
                target = targets[relative]
                if target.exists():
                    target.unlink()
            os.replace(staged_manifest, manifest_target)
        except Exception:
            for relative, previous in snapshots.items():
                path = targets[relative] if relative != MANIFEST_FILE else manifest_target
                if previous is None:
                    if path.exists():
                        try:
                            path.unlink()
                        except OSError:
                            pass
                else:
                    path.parent.mkdir(parents=True, exist_ok=True)
                    temp_restore = path.with_name(path.name + ".restore")
                    temp_restore.write_bytes(previous)
                    os.replace(temp_restore, path)
            raise
    finally:
        import shutil
        shutil.rmtree(staging, ignore_errors=True)

    report = dict(report_base)
    report.update({
        "ok": True,
        "generated": sorted(new_bytes),
        "written": written,
        "unchanged": unchanged,
        "removed": sorted(stale),
    })
    report_path = work_dir / REPORT_FILE
    framing.write_json_atomic(report_path, report)
    return report, report_path


def compact_compile_report(report, report_path):
    return {
        "ok": report["ok"],
        "hf_app": report["hf_app"],
        "duration": report["duration"],
        "generated_count": len(report["generated"]),
        "written_count": len(report["written"]),
        "removed_count": len(report["removed"]),
        "warning_count": len(report["warnings"]),
        "report_path": str(report_path),
    }
