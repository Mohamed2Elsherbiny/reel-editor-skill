"""Best-effort static parsers for hand-authored and compiled HyperFrames HTML."""

import ast
from html.parser import HTMLParser
import math
import posixpath
import re
from urllib.parse import unquote

from transcript import finding

VOID_TAGS = {"area", "base", "br", "col", "embed", "hr", "img", "input", "link",
             "meta", "param", "source", "track", "wbr"}
SIMPLE_SELECTOR_RE = re.compile(r"^([.#])([A-Za-z0-9_-]+)$")


class Node:
    def __init__(self, tag, attrs, line=0, parent=None):
        self.tag = tag
        self.attrs = attrs
        self.line = line
        self.parent = parent
        self.children = []
        self.texts = []
        self.content = []

    def classes(self):
        return set((self.attrs.get("class") or "").split())

    def has_class(self, name):
        return name in self.classes()


class _TreeParser(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.root = Node("#document", {}, 0, None)
        self.stack = [self.root]

    def handle_starttag(self, tag, attrs):
        node = Node(tag.lower(), {key.lower(): (value if value is not None else "") for key, value in attrs},
                    self.getpos()[0], self.stack[-1])
        self.stack[-1].children.append(node)
        self.stack[-1].content.append(("child", node))
        if node.tag not in VOID_TAGS:
            self.stack.append(node)

    def handle_startendtag(self, tag, attrs):
        node = Node(tag.lower(), {key.lower(): (value if value is not None else "") for key, value in attrs},
                    self.getpos()[0], self.stack[-1])
        self.stack[-1].children.append(node)
        self.stack[-1].content.append(("child", node))

    def handle_endtag(self, tag):
        tag = tag.lower()
        for index in range(len(self.stack) - 1, 0, -1):
            if self.stack[index].tag == tag:
                del self.stack[index:]
                return

    def handle_data(self, data):
        self.stack[-1].texts.append(data)
        self.stack[-1].content.append(("text", data))


def parse_html(text):
    parser = _TreeParser()
    try:
        parser.feed(text)
        parser.close()
    except Exception:
        pass
    return parser.root


def iter_nodes(node):
    yield node
    for child in node.children:
        yield from iter_nodes(child)


def node_text(node):
    parts = []

    def walk(current):
        items = current.content if current.content else (
            [("text", text) for text in current.texts] + [("child", child) for child in current.children]
        )
        for kind, value in items:
            if kind == "text":
                parts.append(value)
            elif value.tag not in ("script", "style"):
                walk(value)

    walk(node)
    return "".join(parts)


def node_raw_text(node):
    return "".join(node.texts)


def find_first(root, predicate):
    for node in iter_nodes(root):
        if predicate(node):
            return node
    return None


def find_all(root, predicate):
    return [node for node in iter_nodes(root) if predicate(node)]


def parse_number(value):
    if value is None:
        return None
    text = str(value).strip()
    if not text or text.lower() in ("nan", "inf", "+inf", "-inf", "infinity"):
        return None
    try:
        number = float(text)
    except ValueError:
        return None
    return number if math.isfinite(number) else None


def parse_css_declarations(text):
    props = {}
    for part in (text or "").split(";"):
        if ":" not in part:
            continue
        key, value = part.split(":", 1)
        key = key.strip().lower()
        value = value.strip()
        if key:
            props[key] = value
    return props


def parse_css_rules(text):
    """Return [(selector, props_dict)] for simple rules, ignoring @-blocks."""
    rules = []
    # Strip comments so they cannot hide braces or selectors.
    cleaned = re.sub(r"/\*.*?\*/", "", text or "", flags=re.S)
    for match in re.finditer(r"([^{}]+)\{([^{}]*)\}", cleaned):
        selector_text = match.group(1).strip()
        if not selector_text or selector_text.startswith("@"):
            continue
        props = parse_css_declarations(match.group(2))
        for selector in selector_text.split(","):
            rules.append((selector.strip(), props))
    for match in re.finditer(r"@font-face\s*\{([^{}]*)\}", cleaned):
        # Parsed above as @-rule skip; fonts are not geometry.
        continue
    return rules


class CssIndex:
    def __init__(self):
        self.rules = []

    def add_css(self, text):
        self.rules.extend(parse_css_rules(text))

    def props_for(self, node):
        props = {}
        classes = node.classes()
        node_id = node.attrs.get("id")
        for selector, rule_props in self.rules:
            match = SIMPLE_SELECTOR_RE.match(selector)
            if not match:
                continue
            kind, name = match.groups()
            if (kind == "." and name in classes) or (kind == "#" and name == node_id):
                props.update(rule_props)
        if node.attrs.get("style"):
            props.update(parse_css_declarations(node.attrs["style"]))
        return props


def css_px(value):
    if value is None:
        return None
    text = str(value).strip().lower()
    match = re.match(r"^(-?\d+(?:\.\d+)?)(px)?$", text)
    if not match:
        return None
    number = float(match.group(1))
    return number if math.isfinite(number) else None


def _local_ref_base(ref):
    ref = (ref or "").strip().split("#", 1)[0].split("?", 1)[0]
    return unquote(ref)


def collect_css_index(root, project_root):
    index = CssIndex()
    project_root = str(project_root)
    for node in iter_nodes(root):
        if node.tag == "style":
            index.add_css(node_raw_text(node))
        elif node.tag == "link" and "stylesheet" in (node.attrs.get("rel") or "").lower():
            ref = _local_ref_base(node.attrs.get("href"))
            if ref and not ref.startswith("/") and not re.match(r"^[a-z]+:", ref, re.I) and ".." not in ref.split("/"):
                css_path = posixpath.normpath(posixpath.join(project_root.replace("\\", "/"), ref))
                try:
                    from pathlib import Path
                    path = Path(css_path)
                    if path.is_file():
                        index.add_css(path.read_text(encoding="utf-8", errors="replace"))
                except OSError:
                    pass
    return index


# --- JavaScript cue extraction (best effort) ---------------------------------

def _find_matching(text, start):
    open_ch = text[start]
    pairs = {"(": ")", "[": "]", "{": "}"}
    close_ch = pairs[open_ch]
    stack = [close_ch]
    index = start + 1
    quote = None
    while index < len(text):
        ch = text[index]
        if quote:
            if ch == "\\":
                index += 2
                continue
            if ch == quote:
                quote = None
            index += 1
            continue
        if ch in ("'", '"', "`"):
            quote = ch
        elif ch in pairs:
            stack.append(pairs[ch])
        elif ch in (")", "]", "}"):
            if stack and ch == stack[-1]:
                stack.pop()
                if not stack:
                    return index
        index += 1
    return None


def _split_top_level(text):
    parts = []
    current = []
    stack = []
    quote = None
    index = 0
    pairs = {"(": ")", "[": "]", "{": "}"}
    while index < len(text):
        ch = text[index]
        if quote:
            current.append(ch)
            if ch == "\\" and index + 1 < len(text):
                current.append(text[index + 1])
                index += 2
                continue
            if ch == quote:
                quote = None
            index += 1
            continue
        if ch in ("'", '"', "`"):
            quote = ch
            current.append(ch)
        elif ch in pairs:
            stack.append(pairs[ch])
            current.append(ch)
        elif ch in (")", "]", "}"):
            if stack and ch == stack[-1]:
                stack.pop()
            current.append(ch)
        elif ch == "," and not stack:
            parts.append("".join(current).strip())
            current = []
        else:
            current.append(ch)
        index += 1
    if current or parts:
        parts.append("".join(current).strip())
    return parts


def _parse_js_string(text, index):
    quote = text[index]
    out = []
    index += 1
    while index < len(text):
        ch = text[index]
        if ch == "\\" and index + 1 < len(text):
            nxt = text[index + 1]
            out.append({"n": "\n", "t": "\t", "r": "\r"}.get(nxt, nxt))
            index += 2
            continue
        if ch == quote:
            return "".join(out), index + 1
        out.append(ch)
        index += 1
    raise ValueError("unterminated string")


def _parse_js_literal(text, index):
    length = len(text)
    while index < length and text[index].isspace():
        index += 1
    if index >= length:
        raise ValueError("unexpected end")
    ch = text[index]
    if ch == "[":
        values = []
        index += 1
        while True:
            while index < length and text[index].isspace():
                index += 1
            if index >= length:
                raise ValueError("unterminated array")
            if text[index] == "]":
                return values, index + 1
            value, index = _parse_js_literal(text, index)
            values.append(value)
            while index < length and text[index].isspace():
                index += 1
            if index < length and text[index] == ",":
                index += 1
            elif index < length and text[index] == "]":
                return values, index + 1
            else:
                raise ValueError("expected comma or ]")
    if ch in ("'", '"', "`"):
        return _parse_js_string(text, index)
    match = re.match(r"[-+]?(?:\d+(?:\.\d*)?|\.\d+)(?:[eE][-+]?\d+)?", text[index:])
    if match:
        raw = match.group(0)
        value = float(raw) if any(c in raw for c in ".eE") else int(raw)
        return value, index + len(raw)
    for word, value in (("true", True), ("false", False), ("null", None), ("undefined", None)):
        if text.startswith(word, index):
            return value, index + len(word)
    raise ValueError("unsupported literal")


def _eval_expr(expr, env):
    expr = (expr or "").strip()
    if not expr:
        return None
    # JavaScript allows bare leading-dot numbers such as `.3`; Python does not.
    expr = re.sub(r"(?<![\w.])\.(\d)", r"0.\1", expr)
    try:
        tree = ast.parse(expr, mode="eval")
    except SyntaxError:
        return None

    def visit(node):
        if isinstance(node, ast.Expression):
            return visit(node.body)
        if isinstance(node, ast.Constant) and isinstance(node.value, (int, float)) and not isinstance(node.value, bool):
            return float(node.value)
        if isinstance(node, ast.Name):
            return env.get(node.id)
        if isinstance(node, ast.UnaryOp) and isinstance(node.op, (ast.UAdd, ast.USub)):
            value = visit(node.operand)
            if value is None:
                return None
            return value if isinstance(node.op, ast.UAdd) else -value
        if isinstance(node, ast.BinOp) and isinstance(node.op, (ast.Add, ast.Sub, ast.Mult, ast.Div)):
            left, right = visit(node.left), visit(node.right)
            if left is None or right is None:
                return None
            if isinstance(node.op, ast.Add):
                return left + right
            if isinstance(node.op, ast.Sub):
                return left - right
            if isinstance(node.op, ast.Mult):
                return left * right
            if right == 0:
                return None
            return left / right
        return None

    value = visit(tree)
    return float(value) if isinstance(value, (int, float)) and math.isfinite(value) else None


def _find_loops(script):
    loops = []
    pattern = re.compile(r"for\s*\(\s*(?:const|let|var)\s*\[([^\]]*)\]\s+of\s+")
    for match in pattern.finditer(script):
        bindings = [part.strip() for part in match.group(1).split(",") if part.strip()]
        array_start = match.end()
        if array_start >= len(script) or script[array_start] != "[":
            continue
        try:
            rows, after_array = _parse_js_literal(script, array_start)
        except ValueError:
            continue
        cursor = after_array
        while cursor < len(script) and script[cursor].isspace():
            cursor += 1
        if cursor >= len(script) or script[cursor] != "{":
            continue
        body_end = _find_matching(script, cursor)
        if body_end is None:
            continue
        numeric_rows = []
        for row in rows:
            if isinstance(row, list):
                numeric_rows.append(dict(zip(bindings, row)))
        loops.append({"bindings": bindings, "rows": numeric_rows,
                      "body_start": cursor + 1, "body_end": body_end})
    return loops


def _envs_for(call_pos, loops):
    envs = [{}]
    for loop in loops:
        if not (loop["body_start"] <= call_pos < loop["body_end"]):
            continue
        expanded = []
        for env in envs:
            for row in loop["rows"]:
                merged = dict(env)
                for key, value in row.items():
                    if isinstance(value, (int, float)) and not isinstance(value, bool):
                        merged[key] = float(value)
                expanded.append(merged)
        envs = expanded
        if not envs:
            break
    return envs


def _object_props(text):
    props = {}
    inner = text.strip()
    if inner.startswith("{") and inner.endswith("}"):
        inner = inner[1:-1]
    for part in _split_top_level(inner):
        if ":" not in part:
            continue
        key, value = part.split(":", 1)
        key = key.strip().strip("'\"")
        if re.match(r"^[A-Za-z_$][\w$]*$", key):
            props[key] = value.strip()
    return props


def _unquote_target(raw):
    text = raw.strip()
    if not text:
        return []
    if text[0] in ("'", '"'):
        try:
            value, end = _parse_js_string(text, 0)
            if end == len(text):
                return [value]
        except ValueError:
            return []
    if text.startswith("["):
        try:
            value, end = _parse_js_literal(text, 0)
            if end == len(text) and isinstance(value, list):
                return [str(item) for item in value if isinstance(item, str)]
        except ValueError:
            return []
    return []


def extract_tweens(script):
    """Extract GSAP-style timeline tween calls with numeric positions where evaluable."""
    loops = _find_loops(script)
    calls = []
    pattern = re.compile(r"[A-Za-z_$][\w$]*\s*\.\s*(fromTo|to|from|set)\s*\(")
    for match in pattern.finditer(script):
        open_index = match.end() - 1
        close_index = _find_matching(script, open_index)
        if close_index is None:
            continue
        args = _split_top_level(script[open_index + 1:close_index])
        method = match.group(1)
        if method == "fromTo":
            if len(args) < 3:
                continue
            target_raw, from_vars, to_vars = args[0], args[1], args[2]
            pos_raw = args[3] if len(args) > 3 else "0"
            vars_text = to_vars
        else:
            if len(args) < 2:
                continue
            target_raw, vars_text = args[0], args[1]
            pos_raw = args[2] if len(args) > 2 else "0"
            from_vars = None
        props = _object_props(vars_text)
        for env in _envs_for(open_index, loops):
            position = _eval_expr(pos_raw, env)
            if position is None:
                continue
            duration = _eval_expr(props.get("duration", "0"), env)
            delay = _eval_expr(props.get("delay", "0"), env)
            scale = _eval_expr(props["scale"], env) if "scale" in props else None
            opacity = _eval_expr(props["opacity"], env) if "opacity" in props else None
            calls.append({
                "method": method,
                "targets": _unquote_target(target_raw),
                "position": position,
                "duration": duration if duration is not None else 0.0,
                "delay": delay if delay is not None else 0.0,
                "scale": scale,
                "opacity": opacity,
                "raw_target": target_raw,
                "raw_position": pos_raw,
            })
    return calls


def scan_forbidden_js(script, file=None):
    """Static ban on nondeterministic, timer, and network APIs in composition scripts."""
    patterns = (
        (r"Math\s*\.\s*random\b", "nondeterministic_random", "Math.random is not deterministic."),
        (r"Date\s*\.\s*now\b|\bnew\s+Date\b|performance\s*\.\s*now\b",
         "nondeterministic_time", "Current-time APIs are not deterministic."),
        (r"\bsetTimeout\s*\(|\bsetInterval\s*\(|\brequestAnimationFrame\s*\(",
         "runtime_timer", "Runtime timers are forbidden in seekable compositions."),
        (r"\bfetch\s*\(|\bXMLHttpRequest\b|\bWebSocket\b|\bsendBeacon\b",
         "network_fetch", "Network requests are forbidden in compositions."),
    )
    findings = []
    for pattern, code, message in patterns:
        for match in re.finditer(pattern, script):
            line = script.count("\n", 0, match.start()) + 1
            findings.append(finding(code, message, file=file, line=line))
    return findings


def zoom_actions_from_tweens(tweens):
    """Convert #video-stage scale tweens into zoom-open/close actions."""
    actions = []
    for cue in tweens:
        if "#video-stage" not in cue["targets"]:
            continue
        if cue["scale"] is None:
            continue
        if cue["method"] in ("to", "fromTo") and cue["scale"] > 1.0 + 1e-9:
            actions.append({"action": "open", "position": cue["position"], "scale": cue["scale"],
                            "duration": cue["duration"], "method": cue["method"]})
        elif cue["method"] in ("to", "set") and abs(cue["scale"] - 1.0) <= 1e-9:
            actions.append({"action": "close", "position": cue["position"], "scale": 1.0,
                            "duration": cue["duration"], "method": cue["method"]})
        elif cue["method"] == "fromTo" and abs(cue["scale"] - 1.0) <= 1e-9:
            # A fromTo whose destination is 1 is a return tween; only treat as
            # close when the starting scale is above 1.
            continue
    actions.sort(key=lambda item: (item["position"], 0 if item["action"] == "open" else 1))
    zooms = []
    active = None
    for item in actions:
        if item["action"] == "open":
            if active is not None:
                # A new zoom opened without a return: close the previous at this time.
                active["end"] = item["position"]
                active["implicit_return"] = True
                zooms.append(active)
            active = {"start": item["position"], "scale": item["scale"], "end": None,
                      "implicit_return": False}
        elif item["action"] == "close" and active is not None:
            active["end"] = item["position"]
            active["implicit_return"] = False
            zooms.append(active)
            active = None
    if active is not None:
        zooms.append(active)
    return zooms
