"""Timed transcript parsing and caption/transcript semantic checks."""

import difflib
import json
import math
from pathlib import Path
import re

TOL_TRANSCRIPT = 0.35
MAX_CAPTION_WORDS = 4
WORD_RE = re.compile(r"[^\W_]+(?:'[^\W_]+)?", re.UNICODE)
PHRASE_RE = re.compile(
    r"^\s*([-+]?(?:\d+(?:\.\d*)?|\.\d+))\s*-\s*([-+]?(?:\d+(?:\.\d*)?|\.\d+))\s+(.+?)\s*$"
)
HEADER_RE = re.compile(r"^\s*start\s*-\s*end\b", re.IGNORECASE)
SRT_TIME = r"[0-9]{2}:[0-5][0-9]:[0-5][0-9],[0-9]{3}"
SRT_RANGE_RE = re.compile(rf"({SRT_TIME})\s*-->\s*({SRT_TIME})")


def is_number(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def finding(code, message, severity="error", **extra):
    item = {"code": code, "severity": severity, "message": message}
    for key, value in extra.items():
        if value is not None:
            item[key] = value
    return item


def normalize_tokens(text):
    """Case/punctuation-insensitive word tokens for comparison."""
    return [m.group(0).lower() for m in WORD_RE.finditer(text or "")]


def group_words(words, max_len=MAX_CAPTION_WORDS):
    """Split a token list into balanced 1..max_len chunks (never a 1-word tail from 5)."""
    chunks = []
    remaining = list(words)
    while remaining:
        take = min(max_len, len(remaining))
        if len(remaining) - take == 1 and take > 1:
            take -= 1
        chunks.append(remaining[:take])
        remaining = remaining[take:]
    return chunks


def _parse_word_json(text, path):
    findings = []
    try:
        data = json.loads(text)
    except ValueError as exc:
        return None, [finding("transcript_invalid_format", f"Transcript JSON is invalid: {exc}", file=str(path))]
    if not isinstance(data, dict) or not isinstance(data.get("words"), list):
        return None, [finding("transcript_invalid_format",
                              'Word-level transcript JSON must be {"version": 1, "words": [{"text","start","end"}]}.',
                              file=str(path))]
    words = []
    for index, item in enumerate(data["words"]):
        where = f"words[{index}]"
        if not isinstance(item, dict) or not isinstance(item.get("text"), str) or not item["text"].strip():
            findings.append(finding("transcript_invalid_format",
                                    f"Word-level transcript {where} needs non-empty text.", file=str(path), index=index))
            continue
        start, end = item.get("start"), item.get("end")
        if not is_number(start) or not is_number(end):
            findings.append(finding("transcript_invalid_time",
                                    f"Word-level transcript {where} start/end must be finite numbers.",
                                    file=str(path), index=index))
            continue
        words.append({"text": item["text"].strip(), "start": float(start), "end": float(end), "index": index})
    if not words:
        if not findings:
            findings.append(finding("transcript_invalid_format", "Word-level transcript has no words.", file=str(path)))
        return None, findings
    transcript = {"kind": "words", "words": words, "phrases": [], "path": str(path)}
    findings.extend(validate_transcript_structure(transcript, None, file=str(path)))
    return transcript, findings


def _parse_phrase_text(text, path):
    findings = []
    phrases = []
    lines = text.splitlines()
    for line_no, line in enumerate(lines, 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#") or HEADER_RE.match(stripped):
            continue
        match = PHRASE_RE.match(line)
        if not match:
            findings.append(finding("transcript_invalid_format",
                                    f"Transcript line {line_no} does not match 'start - end  text'.",
                                    file=str(path), line=line_no))
            continue
        start, end, phrase_text = float(match.group(1)), float(match.group(2)), match.group(3).strip()
        if not phrase_text:
            findings.append(finding("transcript_invalid_format",
                                    f"Transcript line {line_no} has no text.", file=str(path), line=line_no))
            continue
        phrases.append({"start": start, "end": end, "text": phrase_text, "line": line_no})
    if not phrases and not findings:
        findings.append(finding("transcript_invalid_format", "Transcript has no timed phrases.", file=str(path)))
        return None, findings
    transcript = {"kind": "phrases", "phrases": phrases, "words": [], "path": str(path)}
    findings.extend(validate_transcript_structure(transcript, None, file=str(path)))
    return transcript, findings


def _srt_seconds(timestamp):
    hours, minutes, seconds, millis = map(int, re.split("[:,]", timestamp))
    return hours * 3600 + minutes * 60 + seconds + millis / 1000


def _parse_srt(text, path):
    """Treat each numbered plain-text cue as one phrase, even across lines."""
    phrases, findings = [], []
    lines = text.splitlines()
    i = 0
    while i < len(lines):
        if not lines[i].strip():
            i += 1
            continue
        start = i
        while i < len(lines) and lines[i].strip():
            i += 1
        cue = [line.strip() for line in lines[start:i]]
        if not re.fullmatch(r"[0-9]+", cue[0]):
            findings.append(finding("transcript_invalid_format", "Expected an SRT cue number.",
                                    file=str(path), line=start + 1))
            continue
        line_no = start + 2
        match = SRT_RANGE_RE.fullmatch(cue[1]) if len(cue) > 1 else None
        if not match:
            findings.append(finding("transcript_invalid_format",
                                    f"SRT line {line_no} needs HH:MM:SS,mmm --> HH:MM:SS,mmm.",
                                    file=str(path), line=line_no))
            continue
        if len(cue) < 3 or any(SRT_RANGE_RE.fullmatch(line) for line in cue[2:]):
            findings.append(finding("transcript_invalid_format",
                                    f"SRT cue {cue[0]} needs text and a blank line before the next cue.",
                                    file=str(path), line=line_no))
            continue
        phrases.append({"start": _srt_seconds(match[1]), "end": _srt_seconds(match[2]),
                        "text": " ".join(cue[2:]), "line": line_no})
    if not phrases:
        return None, findings or [finding("transcript_invalid_format", "SRT has no cues.", file=str(path))]
    return {"kind": "phrases", "phrases": phrases, "words": [], "path": str(path)}, findings


def load_transcript(path, duration=None):
    """Parse timed phrases, plain-text SRT or word-level JSON.

    Returns (transcript_or_None, findings). Structural timing problems are
    reported as findings rather than raising so `audit` can summarize them.
    """
    path = Path(path).expanduser()
    if not path.is_file():
        return None, [finding("transcript_missing", f"Transcript file not found: {path}", file=str(path))]
    is_srt = path.suffix.lower() == ".srt"
    try:
        text = path.read_text(encoding="utf-8-sig" if is_srt else "utf-8")
    except (OSError, UnicodeDecodeError) as exc:
        return None, [finding("transcript_unreadable", f"Could not read transcript: {exc}", file=str(path))]
    if is_srt:
        transcript, findings = _parse_srt(text, path)
    elif path.suffix.lower() == ".json" or text.lstrip().startswith("{"):
        transcript, findings = _parse_word_json(text, path)
    else:
        transcript, findings = _parse_phrase_text(text, path)
    if transcript is None:
        return None, findings
    findings.extend(validate_transcript_structure(transcript, duration, file=str(path)))
    # De-duplicate structural findings collected before duration was known.
    unique = []
    seen = set()
    for item in findings:
        signature = (item.get("code"), item.get("message"), item.get("line"), item.get("index"), item.get("time"))
        if signature not in seen:
            seen.add(signature)
            unique.append(item)
    return transcript, unique


def validate_transcript_structure(transcript, duration=None, file=None):
    findings = []
    if transcript["kind"] == "words":
        entries = transcript["words"]
        label = "word"
    else:
        entries = transcript["phrases"]
        label = "phrase"
    previous_end = None
    previous_key = None
    for index, entry in enumerate(entries):
        start, end = entry.get("start"), entry.get("end")
        extra = {"file": file}
        if "line" in entry:
            extra["line"] = entry["line"]
        if "index" in entry:
            extra["index"] = entry["index"]
        if not is_number(start) or not is_number(end):
            findings.append(finding("transcript_invalid_time",
                                    f"Transcript {label} {index + 1} has non-finite time.", **extra))
            continue
        if start < 0:
            findings.append(finding("transcript_invalid_time",
                                    f"Transcript {label} {index + 1} starts before 0.", time=start, **extra))
        if end <= start:
            findings.append(finding("transcript_invalid_time",
                                    f"Transcript {label} {index + 1} ends at or before its start.", time=start, **extra))
        if previous_end is not None and start < previous_end - 1e-6:
            findings.append(finding("transcript_out_of_order",
                                    f"Transcript {label} {index + 1} overlaps or precedes the previous {label}.",
                                    time=start, **extra))
        if duration is not None and end > duration + TOL_TRANSCRIPT:
            findings.append(finding("transcript_out_of_bounds",
                                    f"Transcript {label} {index + 1} ends after the video duration ({duration}).",
                                    time=end, **extra))
        if previous_end is None or end > previous_end:
            previous_end = end
    return findings


def _word_tokens_with_times(transcript):
    """Flatten transcript text into timed normalized tokens."""
    tokens = []
    if transcript["kind"] == "words":
        for word in transcript["words"]:
            norms = normalize_tokens(word["text"])
            for norm in norms:
                tokens.append({"norm": norm, "start": word["start"], "end": word["end"],
                               "word_start": word["start"], "word_end": word["end"]})
        return tokens
    for phrase_index, phrase in enumerate(transcript["phrases"]):
        norms = normalize_tokens(phrase["text"])
        for norm in norms:
            tokens.append({"norm": norm, "start": phrase["start"], "end": phrase["end"],
                           "phrase": phrase_index})
    return tokens


def captions_word_list(captions):
    """Flatten caption beats into normalized words plus their beat index."""
    words = []
    for beat_index, caption in enumerate(captions):
        for norm in normalize_tokens(caption.get("text", "")):
            words.append({"norm": norm, "beat": beat_index})
    return words


def compare_captions_to_transcript(captions, transcript, duration=None, file=None, source="plan"):
    """Check caption wording/order/coverage and timing against a transcript."""
    findings = []
    ttokens = _word_tokens_with_times(transcript)
    cwords = captions_word_list(captions)
    c_norms = [item["norm"] for item in cwords]
    t_norms = [item["norm"] for item in ttokens]
    if not caption_matches(captions, transcript):
        matcher = difflib.SequenceMatcher(a=t_norms, b=c_norms, autojunk=False)
        missing = extra = 0
        for tag, i1, i2, j1, j2 in matcher.get_opcodes():
            if tag in ("delete", "replace"):
                missing += i2 - i1
            if tag in ("insert", "replace"):
                extra += j2 - j1
        first = next((i for i in range(min(len(t_norms), len(c_norms))) if t_norms[i] != c_norms[i]),
                     min(len(t_norms), len(c_norms)))
        findings.append(finding(
            "caption_transcript_mismatch",
            f"Caption words do not match the transcript wording/order ({missing} missing, {extra} extra).",
            file=file, source=source, missing=missing, extra=extra, first_difference_index=first,
        ))
        return findings

    # Identical normalized wording: map beat index -> token positions.
    beat_ranges = {}
    token_index = 0
    for beat_index, caption in enumerate(captions):
        count = len(normalize_tokens(caption.get("text", "")))
        if count:
            beat_ranges[beat_index] = (token_index, token_index + count)
            token_index += count
    if transcript["kind"] == "words":
        for beat_index, caption in enumerate(captions):
            if beat_index not in beat_ranges:
                continue
            first, last = beat_ranges[beat_index]
            start = ttokens[first]["start"]
            end = ttokens[last - 1]["end"]
            if abs(float(caption["start"]) - start) > TOL_TRANSCRIPT:
                findings.append(finding(
                    "caption_timing_mismatch",
                    f"Caption beat {beat_index + 1} starts at {caption['start']}s; transcript word starts at {start:.3f}s.",
                    file=file, source=source, time=float(caption["start"]), expected=start,
                ))
            if abs(float(caption["end"]) - end) > TOL_TRANSCRIPT:
                findings.append(finding(
                    "caption_timing_mismatch",
                    f"Caption beat {beat_index + 1} ends at {caption['end']}s; transcript word ends at {end:.3f}s.",
                    file=file, source=source, time=float(caption["end"]), expected=end,
                ))
        return findings

    # Phrase-level transcript: check beats stay inside phrase windows and cover boundaries.
    phrases = transcript["phrases"]
    beat_phrases = {}
    for beat_index, (first, last) in beat_ranges.items():
        phrase_ids = {ttokens[i].get("phrase") for i in range(first, last)}
        if len(phrase_ids) != 1:
            findings.append(finding(
                "caption_phrase_span",
                f"Caption beat {beat_index + 1} spans multiple transcript phrases.",
                file=file, source=source, time=float(captions[beat_index]["start"]),
            ))
            continue
        phrase_id = next(iter(phrase_ids))
        beat_phrases[beat_index] = phrase_id
        phrase = phrases[phrase_id]
        cap_start, cap_end = float(captions[beat_index]["start"]), float(captions[beat_index]["end"])
        if cap_start < phrase["start"] - TOL_TRANSCRIPT or cap_end > phrase["end"] + TOL_TRANSCRIPT:
            findings.append(finding(
                "caption_timing_outside_phrase",
                f"Caption beat {beat_index + 1} ({cap_start:.3f}-{cap_end:.3f}s) leaves transcript phrase {phrase_id + 1} "
                f"({phrase['start']:.3f}-{phrase['end']:.3f}s).",
                file=file, source=source, time=cap_start,
            ))
    for phrase_id, phrase in enumerate(phrases):
        beat_ids = [b for b, p in beat_phrases.items() if p == phrase_id]
        if not beat_ids:
            continue
        first_beat = captions[beat_ids[0]]
        last_beat = captions[beat_ids[-1]]
        if abs(float(first_beat["start"]) - phrase["start"]) > TOL_TRANSCRIPT:
            findings.append(finding(
                "caption_phrase_boundary_mismatch",
                f"Transcript phrase {phrase_id + 1} starts at {phrase['start']:.3f}s but its first caption beat starts at "
                f"{float(first_beat['start']):.3f}s.",
                file=file, source=source, time=float(first_beat["start"]),
            ))
        if abs(float(last_beat["end"]) - phrase["end"]) > TOL_TRANSCRIPT:
            findings.append(finding(
                "caption_phrase_boundary_mismatch",
                f"Transcript phrase {phrase_id + 1} ends at {phrase['end']:.3f}s but its last caption beat ends at "
                f"{float(last_beat['end']):.3f}s.",
                file=file, source=source, time=float(last_beat["end"]),
            ))
    return findings


def caption_matches(captions, transcript):
    c_norms = [norm for caption in captions for norm in normalize_tokens(caption.get("text", ""))]
    if transcript["kind"] == "words":
        t_norms = [norm for word in transcript["words"] for norm in normalize_tokens(word["text"])]
    else:
        t_norms = [norm for phrase in transcript["phrases"] for norm in normalize_tokens(phrase["text"])]
    return c_norms == t_norms


def build_captions_from_transcript(transcript):
    """Propose 1-4 word caption beats from a validated transcript (no accents)."""
    beats = []
    if transcript["kind"] == "words":
        words = transcript["words"]
        for chunk in group_words(words):
            first, last = chunk[0], chunk[-1]
            beats.append({
                "start": round(float(first["start"]), 3),
                "end": round(float(last["end"]), 3),
                "text": " ".join(word["text"] for word in chunk),
            })
        return beats
    for phrase in transcript["phrases"]:
        tokens = phrase["text"].split()
        if not tokens:
            continue
        chunks = group_words(tokens)
        total_chars = sum(len(token) for token in tokens) or 1
        phrase_start, phrase_end = float(phrase["start"]), float(phrase["end"])
        span = max(0.0, phrase_end - phrase_start)
        cursor_chars = 0
        for chunk in chunks:
            chunk_chars = sum(len(token) for token in chunk)
            start = phrase_start + span * (cursor_chars / total_chars)
            cursor_chars += chunk_chars
            end = phrase_start + span * (cursor_chars / total_chars)
            start_r, end_r = round(start, 3), round(end, 3)
            if end_r <= start_r:
                end_r = round(min(phrase_end, start_r + 0.001), 3)
                if end_r <= start_r:
                    end_r = round(start_r + 0.001, 3)
            beats.append({"start": start_r, "end": end_r, "text": " ".join(chunk)})
    return beats


def transcript_summary(transcript):
    if transcript is None:
        return None
    return {
        "kind": transcript["kind"],
        "words": len(transcript["words"]) if transcript["kind"] == "words" else
                 sum(len(normalize_tokens(p["text"])) for p in transcript["phrases"]),
        "phrases": len(transcript["phrases"]) if transcript["kind"] == "phrases" else len(transcript["words"]),
        "estimated_inner_timings": transcript["kind"] == "phrases",
    }
