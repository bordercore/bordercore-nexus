#!/usr/bin/env python3
"""Design-system checks for Bordercore. Standard library only: no Django, no database."""

from __future__ import annotations

import json
import re
import subprocess
import sys
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
THEMES_REL = "bordercore/static/scss/themes"

_DECL_RE = re.compile(r"(--[a-zA-Z0-9_-]+)\s*:\s*([^;}]*)")
# A series hue is a literal angle, or var(--accent-h) to follow the theme accent.
_SERIES_RE = re.compile(
    r"(--series-\d+)\s*:\s*oklch\(\s*[\d.]+%?\s+[\d.]+\s+([\d.]+(?:deg)?|var\(--accent-h\))\s*\)"
)
_ACCENT_H_RE = re.compile(r"--accent-h\s*:\s*([\d.]+)")


def _strip_comments(text: str) -> str:
    # "//" also appears inside url(https://...), so only strip it at line start or after whitespace.
    text = re.sub(r"/\*.*?\*/", "", text, flags=re.DOTALL)
    return re.sub(r"(^|\s)//[^\n]*", r"\1", text)


def _declared_tokens(text: str) -> set[str]:
    return {m.group(1) for m in _DECL_RE.finditer(_strip_comments(text))}


def _root_blocks(text: str, include_themed: bool = False) -> list[str]:
    """Return the bodies of bare ``:root { ... }`` blocks, optionally with ``:root[color-mode=...]``."""
    text = _strip_comments(text)
    bodies = []
    pattern = r":root(?:\[color-mode=[^\]]*\])?\s*\{" if include_themed else r":root\s*\{"
    for match in re.finditer(pattern, text):
        depth = 1
        i = match.end()
        while i < len(text) and depth:
            depth += {"{": 1, "}": -1}.get(text[i], 0)
            i += 1
        bodies.append(text[match.end():i - 1])
    return bodies


def _root_tokens(themes_dir: Path) -> set[str]:
    tokens: set[str] = set()
    for name in ("_index.scss", "_tokens.scss"):
        path = themes_dir / name
        if path.exists():
            for body in _root_blocks(path.read_text()):
                tokens |= _declared_tokens(body)
    return tokens


def check_token_completeness(themes_dir: Path) -> list[str]:
    """Every token a theme defines must exist in all themes or have a :root fallback."""
    per_theme = {
        path.stem.removeprefix("_"): _declared_tokens(path.read_text())
        for path in sorted(themes_dir.glob("_theme-*.scss"))
    }
    fallback = _root_tokens(themes_dir)
    errors = []
    for token in sorted(set().union(*per_theme.values()) - fallback):
        missing = [name for name, tokens in per_theme.items() if token not in tokens]
        if missing:
            errors.append(f"{token} is not defined in theme(s) {', '.join(missing)} and has no :root fallback")
    return errors


def _hue_gap(a: float, b: float) -> float:
    diff = abs(a - b) % 360
    return min(diff, 360 - diff)


def check_series_distinct(themes_dir: Path, min_degrees: float = 25) -> list[str]:
    """Series hues within one theme must differ by at least min_degrees (circular)."""
    errors = []
    for path in sorted(themes_dir.glob("_theme-*.scss")):
        theme = path.stem.removeprefix("_")
        text = _strip_comments(path.read_text())
        accent_h = _ACCENT_H_RE.search(text)
        hues: dict[str, float] = {}
        for m in _SERIES_RE.finditer(text):
            if m.group(2).startswith("var("):
                if accent_h is None:
                    errors.append(f"{theme}: {m.group(1)} uses --accent-h but the theme defines none")
                    continue
                hues[m.group(1)] = float(accent_h.group(1))
            else:
                hues[m.group(1)] = float(m.group(2).removesuffix("deg"))
        names = sorted(hues)
        for i, first in enumerate(names):
            for second in names[i + 1:]:
                gap = _hue_gap(hues[first], hues[second])
                if gap < min_degrees:
                    errors.append(
                        f"{theme}: {first} and {second} differ by only {gap:g} degrees"
                    )
    return errors


_DOC_TOKEN_RE = re.compile(r"`(--[a-zA-Z0-9_-]+)`")
_PAGE_TOKEN_RE = re.compile(r"--[a-zA-Z0-9_-]+")


def check_docs_integrity(
    tokens_md: Path, themes_dir: Path, page_tokens: Path | None = None
) -> list[str]:
    """TOKENS.md and the theme SCSS must list the same tokens; page_tokens must show them all."""
    documented = set(_DOC_TOKEN_RE.findall(tokens_md.read_text()))
    declared: set[str] = set()
    for path in sorted(themes_dir.glob("*.scss")):
        declared |= _declared_tokens(path.read_text())
    errors = [
        f"{token} is declared in themes/*.scss but missing from TOKENS.md"
        for token in sorted(declared - documented)
    ]
    errors += [
        f"{token} is in TOKENS.md but not declared in themes/*.scss"
        for token in sorted(documented - declared)
    ]
    if page_tokens is not None:
        shown = set(_PAGE_TOKEN_RE.findall(page_tokens.read_text()))
        errors += [
            f"{token} is declared in themes/*.scss but missing from {page_tokens.name}"
            for token in sorted(declared - shown)
        ]
    return errors


@dataclass
class Scale:
    font_px: set[float] = field(default_factory=set)
    radius: set[str] = field(default_factory=set)


def load_scale(tokens_path: Path) -> Scale:
    """Read the type-size and radius scales from one tokens file."""
    scale = Scale()
    for body in _root_blocks(tokens_path.read_text(), include_themed=True):
        for name, value in _DECL_RE.findall(body):
            value = value.strip()
            if name.startswith("--text-"):
                match = re.fullmatch(r"([\d.]+)px", value)
                if match:
                    scale.font_px.add(float(match.group(1)))
            elif (name == "--radius" or name.startswith("--radius-")) and re.fullmatch(r"[\d.]+px", value):
                scale.radius.add(value)
    return scale


@dataclass(frozen=True)
class Violation:
    path: str
    line: int
    rule: str
    detail: str


SCSS_REL = "bordercore/static/scss"
FRONT_END_REL = "bordercore/front-end"
EXCEPTIONS_REL = "design/EXCEPTIONS.md"
BASELINE_REL = "design/violations-baseline.json"
TOKENS_DOC_REL = "design/TOKENS.md"
PAGE_TOKENS_REL = "bordercore/front-end/react/design-system/tokens.ts"

# Everything a --staged run reads from the index.
_INDEX_PATHSPECS = (
    "design",
    SCSS_REL,
    FRONT_END_REL,
    "bordercore/templates",
    ":(glob)bordercore/*/templates/**",
)
_NON_APP_DIRS = {"node_modules", "templates", "front-end", "static"}
_TEST_SUFFIXES = (".test.tsx", ".test.ts")
OVERRIDE_MARKER = "[design-baseline-override]"

# A declaration ends at ";" or the closing "}", may span lines, and may contain #{...}.
_PROP_RE = re.compile(
    r"(?<![\w$-])"
    r"(--[\w-]+|\$[\w-]+|[a-zA-Z-]*(?:#\{[^{}]*\}[\w-]*)+|[a-zA-Z-]+)"
    r"\s*:\s*"
    r"((?:[^;{}#]|#\{[^{}]*\}|#(?!\{))*)(?=[;}])"
)
_AT_ARGS_RE = re.compile(r"@(?:include|mixin|function)\s+[\w.-]+\s*\(")
_RETURN_RE = re.compile(r"@return\s+([^;}]*)")
_IMPORTANT_RE = re.compile(r"\s*!important\s*$", re.IGNORECASE)
_COLOR_FUNC_RE = re.compile(r"\b(?:oklch|oklab|lab|lch|hwb|rgba?|hsla?)\(", re.IGNORECASE)
_HEX_RE = re.compile(r"#[0-9a-fA-F]{3,8}\b")
# A private alias re-declares a shared token (font, easing, type step, radius) under a page prefix.
# Canonical shared tokens (--font-*, --text-*, --radius-*, --ease-*) are not aliases.
_PRIVATE_ALIAS_RE = re.compile(
    r"^--(?!(?:font|text|radius|ease)-)(?:[a-z0-9]+-)+"
    r"(?:font(?:-[a-z]+)?|display|mono|sans|ease(?:-[a-z]+)?|t-[a-z]+|radius(?:-[a-z]+)?)$"
)
_DISPLAY_KEYWORDS = {
    "none", "block", "inline", "inline-block", "flex", "inline-flex", "grid",
    "inline-grid", "contents", "flow-root", "table", "list-item",
}
_FONT_SHORTHAND_SIZE_RE = re.compile(r"(?<![\w./-])(\d*\.?\d+)(px|rem|em)\b", re.IGNORECASE)
_RADIUS_PROPS_RE = re.compile(r"border(-(top|bottom|start|end)-(left|right|start|end))?-radius")
_SIZE_FUNC_RE = re.compile(r"\b(?:calc|clamp|min|max)\(", re.IGNORECASE)
_CSS_KEYWORDS = {"inherit", "initial", "unset", "revert", "revert-layer"}
# A shared font token, optionally falling back to another shared font token.
_SHARED_FONT_RE = re.compile(r"var\(--font-(?:ui|mono|display)(?:,var\(--font-(?:ui|mono|display)\))?\)")
_FONT_FACE_RE = re.compile(r"@font-face\s*\{[^}]*\}")
_FONT_NAME_RE = re.compile(
    r"(?<![\w-])(?:georgia|times(?: new roman)?|arial|helvetica(?: neue)?|verdana|tahoma|trebuchet(?: ms)?"
    r"|courier(?: new)?|palatino|garamond|baskerville|didot|futura|gill sans|optima|cambria|calibri"
    r"|consolas|menlo|monaco|lucida[ \w]*|roboto(?: mono)?|inter|jetbrains mono|space grotesk"
    r"|comic sans(?: ms)?|segoe ui|noto (?:sans|serif)[ \w]*|open sans|lato|montserrat|merriweather"
    r"|playfair(?: display)?|fira (?:code|sans|mono)|source (?:code|sans|serif)[ \w]*|ibm plex[ \w]*"
    r"|sf mono|-apple-system|blinkmacsystemfont|system-ui|ui-monospace|ui-sans-serif|ui-serif"
    r"|sans-serif|serif|monospace|cursive|fantasy)(?![\w-])",
    re.IGNORECASE,
)
_FONT_NAMED_PROP_RE = re.compile(r"(?:^|-)(?:font|typeface|family|serif)(?:-|$)")
_FONT_METRIC_PROP_RE = re.compile(
    r"font-(?:size|weight|style|variant|stretch|feature|variation|optical|kerning|smoothing|synthesis)"
)

_NAMED_COLORS = frozenset(
    """
    aliceblue antiquewhite aqua aquamarine azure beige bisque black blanchedalmond blue blueviolet brown
    burlywood cadetblue chartreuse chocolate coral cornflowerblue cornsilk crimson cyan darkblue darkcyan
    darkgoldenrod darkgray darkgreen darkgrey darkkhaki darkmagenta darkolivegreen darkorange darkorchid
    darkred darksalmon darkseagreen darkslateblue darkslategray darkslategrey darkturquoise darkviolet
    deeppink deepskyblue dimgray dimgrey dodgerblue firebrick floralwhite forestgreen fuchsia gainsboro
    ghostwhite gold goldenrod gray green greenyellow grey honeydew hotpink indianred indigo ivory khaki
    lavender lavenderblush lawngreen lemonchiffon lightblue lightcoral lightcyan lightgoldenrodyellow
    lightgray lightgreen lightgrey lightpink lightsalmon lightseagreen lightskyblue lightslategray
    lightslategrey lightsteelblue lightyellow lime limegreen linen magenta maroon mediumaquamarine
    mediumblue mediumorchid mediumpurple mediumseagreen mediumslateblue mediumspringgreen mediumturquoise
    mediumvioletred midnightblue mintcream mistyrose moccasin navajowhite navy oldlace olive olivedrab
    orange orangered orchid palegoldenrod palegreen paleturquoise palevioletred papayawhip peachpuff peru
    pink plum powderblue purple rebeccapurple red rosybrown royalblue saddlebrown salmon sandybrown
    seagreen seashell sienna silver skyblue slateblue slategray slategrey snow springgreen steelblue tan
    teal thistle tomato turquoise violet wheat white whitesmoke yellow yellowgreen
    """.split()
)

_COLOR_PROPS = {"color", "background", "background-color", "border-color", "fill", "stroke", "outline-color"}
_TW_COLOR_UTILS = (
    "bg", "text", "border", "border-x", "border-y", "border-t", "border-r", "border-b", "border-l",
    "border-s", "border-e", "divide", "outline", "ring", "ring-offset", "shadow", "accent", "caret",
    "fill", "stroke", "decoration", "placeholder", "from", "via", "to",
)
# Only Tailwind's default palette is listed, so names from tailwind.config.js never match.
_TW_PALETTE = (
    "slate", "gray", "zinc", "neutral", "stone", "red", "orange", "amber", "yellow", "lime", "green",
    "emerald", "teal", "cyan", "sky", "blue", "indigo", "violet", "purple", "fuchsia", "pink", "rose",
)
_TW_PALETTE_RE = re.compile(
    rf"(?<![\w-])(?:{'|'.join(_TW_COLOR_UTILS)})"
    rf"-(?:(?:{'|'.join(_TW_PALETTE)})-\d{{2,3}}|white|black)(?:/\d+)?(?![\w-])"
)
_ARBITRARY_RE = re.compile(r"(?P<util>[\w:-]*?[a-z]+)-\[(?P<value>[^\]\s]+)\]")
_ARBITRARY_PROP_RE = re.compile(r"(?<![\w\]-])\[(?P<prop>--[\w-]+|[a-z-]+):(?P<value>[^\]\s]+)\]")
_TYPE_HINT_RE = re.compile(r"^[a-z-]+:")
_JS_STRING_RE = re.compile(r'"[^"\n]*"|\'[^\'\n]*\'|`[^`]*`')
_JS_HEX_RE = re.compile(r"(?<![\w#/&?=-])#(?:[0-9a-fA-F]{8}|[0-9a-fA-F]{6}|[0-9a-fA-F]{3,4})(?![\w-])")
_NON_COLOR_STRING_CONTEXT_RE = re.compile(
    r"(?:\b(?:href|to|id|htmlFor)=\{?|\b(?:querySelector|querySelectorAll|getElementById|closest|matches)\()\s*$"
)
_SVG_COLOR_ATTR_RE = re.compile(
    r"(?<![\w-])(?:fill|stroke|stopColor|floodColor|lightingColor|color)\s*=\s*\{?\s*([\"'])([^\"'\n]*)\1"
)
_JS_FONT_RE = re.compile(r"(?<![\w-])(?:fontFamily|font-family)\s*[:=]\s*\{?\s*([\"'`])(.*?)\1")
_INLINE_STYLE_RE = re.compile(r"(?<![\w-])style=\{")
_STYLE_TAG_RE = re.compile(r"<style\b")
_STYLE_ELEMENT_RE = re.compile(r"<style\b.*?</style\s*>", re.DOTALL)
_ESCAPE_COMMENT = "must remain inline"
_TEMPLATE_TAG_RE = re.compile(r"\{%.*?%\}|\{\{.*?\}\}|\{#.*?#\}", re.DOTALL)
_STYLE_BLOCK_RE = re.compile(r"(<style\b[^>]*>)(.*?)(</style\s*>)", re.DOTALL | re.IGNORECASE)


def _blanked(text: str) -> str:
    return re.sub(r"[^\n]", " ", text)


def _blank_comments(text: str) -> str:
    """Replace comments and url(...) contents with spaces, keeping every newline."""

    def blank(match: re.Match[str]) -> str:
        return _blanked(match.group(0))

    text = re.sub(r"/\*.*?\*/", blank, text, flags=re.DOTALL)
    text = re.sub(r"(?<![^\s])//[^\n]*", blank, text)
    return re.sub(r"url\(([^)]*)\)", lambda mo: "url(" + _blanked(mo.group(1)) + ")", text)


def _line_of(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def _closing_paren(text: str, start: int) -> int:
    """Index of the ")" balancing an opening paren just before start, or -1."""
    depth = 1
    for i in range(start, len(text)):
        depth += {"(": 1, ")": -1}.get(text[i], 0)
        if depth == 0:
            return i
    return -1


def _split_top_level(value: str, separators: str) -> list[str]:
    """Split on separators that sit outside parentheses and quotes; drop empty parts."""
    parts: list[str] = []
    current: list[str] = []
    depth = 0
    quote = ""
    for char in value:
        if quote:
            quote = "" if char == quote else quote
        elif char in "\"'":
            quote = char
        elif char == "(":
            depth += 1
        elif char == ")":
            depth -= 1
        elif depth == 0 and char in separators:
            parts.append("".join(current))
            current = []
            continue
        current.append(char)
    parts.append("".join(current))
    return [part.strip() for part in parts if part.strip()]


def _color_function_is_literal(arguments: str) -> bool:
    """True when any color channel is a hard-coded number. Alpha alone may be literal."""
    if re.search(r"\bfrom\b", arguments):
        return True
    channels = _split_top_level(arguments, "/")
    args = _split_top_level(channels[0], ",") if channels else []
    if len(args) in (2, 4):
        args = args[:-1]
    joined = " ".join(args)
    joined = re.sub(r"--[\w-]+|\$\{[^}]*\}|\$[\w-]+", "", joined)
    return bool(re.search(r"\d", joined))


def _color_function_literals(value: str) -> int:
    count = 0
    for match in _COLOR_FUNC_RE.finditer(value):
        end = _closing_paren(value, match.end())
        if end == -1 or _color_function_is_literal(value[match.end():end]):
            count += 1
    return count


def _color_literals(value: str) -> int:
    return len(_HEX_RE.findall(value)) + _color_function_literals(value)


def _length_px(token: str) -> float | None:
    """A px, rem or em length in pixels, at 16px per rem."""
    match = re.fullmatch(r"(\d*\.?\d+)(px|rem|em)", token.strip(), re.IGNORECASE)
    if not match:
        return None
    factor = 1 if match.group(2).lower() == "px" else 16
    return round(float(match.group(1)) * factor, 4)


def _literal_only_function(value: str) -> bool:
    return bool(_SIZE_FUNC_RE.search(value)) and "var(--" not in value


def _off_scale_font(value: str, scale: Scale) -> bool:
    if _literal_only_function(value):
        return True
    size = _length_px(value)
    return size is not None and size not in scale.font_px


def _off_scale_radius(value: str, scale: Scale) -> list[str]:
    if _literal_only_function(value):
        return [value.strip()]
    bad = []
    for token in _split_top_level(value, " \t\n/"):
        size = _length_px(token)
        if size and f"{size:g}px" not in scale.radius:
            bad.append(token)
    return bad


def _font_item_allowed(item: str) -> bool:
    return bool(_SHARED_FONT_RE.fullmatch(item.replace(" ", ""))) or item.lower() in _CSS_KEYWORDS


def _font_family_allowed(value: str) -> bool:
    items = _split_top_level(value, ",")
    return bool(items) and all(_font_item_allowed(item) for item in items)


def _font_shorthand_allowed(value: str) -> bool:
    if value.lower() in _CSS_KEYWORDS:
        return True
    groups = _split_top_level(value, ",")
    if not groups:
        return False
    first_group = _split_top_level(groups[0], " \t\n")
    return _font_item_allowed(first_group[-1]) and all(_font_item_allowed(item) for item in groups[1:])


def _names_font(name: str, value: str) -> bool:
    """True when a custom property or SCSS variable holds a font name."""
    if _FONT_NAME_RE.search(re.sub(r"--[\w-]+|\$[\w-]+", "", value)):
        return True
    bare = name.lstrip("-$")
    if not _FONT_NAMED_PROP_RE.search(bare) or _FONT_METRIC_PROP_RE.search(bare):
        return False
    return bool(re.match(r"[\"'a-zA-Z]", value)) and "(" not in value and value.lower() not in _CSS_KEYWORDS


def _is_private_alias(name: str, value: str) -> bool:
    if not _PRIVATE_ALIAS_RE.match(name) or _FONT_METRIC_PROP_RE.search(name):
        return False
    words = value.split()
    return not (name.endswith("-display") and words and words[0].lower() in _DISPLAY_KEYWORDS)


def _declaration_violations(prop: str, raw_value: str, scale: Scale) -> list[tuple[str, str]]:
    """Every (rule, detail) one CSS declaration breaks."""
    name = prop.lower()
    value = _IMPORTANT_RE.sub("", raw_value.strip())
    detail = f"{prop}: {value}"
    results: list[tuple[str, str]] = []
    if name.startswith("--") and _is_private_alias(name, value):
        results.append(("private-alias", f"{prop} re-declares a shared token"))
    results += [("color-literal", detail)] * _color_literals(value)
    if name.startswith(("--", "$")) and _names_font(name, value):
        results.append(("font-literal", detail))
    elif name == "font-family" and not _font_family_allowed(value):
        results.append(("font-literal", detail))
    elif name == "font" and not _font_shorthand_allowed(value):
        results.append(("font-literal", detail))
    if name == "font-size" and _off_scale_font(value, scale):
        results.append(("off-scale-font-size", detail))
    elif name == "font":
        sized = _FONT_SHORTHAND_SIZE_RE.search(value)
        if sized and _off_scale_font(sized.group(0), scale):
            results.append(("off-scale-font-size", detail))
    if _RADIUS_PROPS_RE.fullmatch(name):
        results += [("off-scale-radius", f"{prop}: {token}") for token in _off_scale_radius(value, scale)]
    return results


_SELECT_SUBJECT_RE = re.compile(r"(?:&\s*)?select(?![\w-])\S*|\S*\.(?:[\w-]+-)?select(?![\w-])\S*")
_PSEUDO_RE = re.compile(r":{1,2}[\w-]+(?:\([^)]*\))?")
_SELECT_SURFACE_RE = re.compile(
    r"@extend\b|(?<![\w$-])(?:border|background|background-color)\s*:"
    r"(?!\s*(?:none|0|transparent|inherit|initial|unset)\s*(?:!important\s*)?[;}])"
)
_SELECT_ARROW_RE = re.compile(r"(?<![\w$-])appearance\s*:\s*none\b|@include\s+refined-select-chevron\b")


def _rule_blocks(clean: str) -> list[tuple[tuple[str, ...], str, int, str]]:
    """Each rule block as (ancestor selectors, own selector, offset, own declarations)."""
    blocks: list[tuple[tuple[str, ...], str, int, str]] = []
    stack: list[tuple[str, int, list[str]]] = []
    header_start = 0
    index = 0
    while index < len(clean):
        char = clean[index]
        if clean.startswith("#{", index):
            index = clean.find("}", index) + 1 or len(clean)
            continue
        if char == "{":
            header = " ".join(clean[header_start:index].split())
            if stack:
                stack[-1][2].append(clean[header_start:index])
            stack.append((header, header_start, []))
            header_start = index + 1
        elif char == "}" and stack:
            header, offset, own = stack.pop()
            own.append(clean[header_start:index + 1])
            ancestors = tuple(h for h, _, _ in stack if not h.startswith("@"))
            blocks.append((ancestors, header, offset + len(clean[offset:]) - len(clean[offset:].lstrip()), "".join(own)))
            header_start = index + 1
        elif char == ";":
            if stack:
                stack[-1][2].append(clean[header_start:index + 1])
            header_start = index + 1
        index += 1
    return blocks


def _native_select_arrows(clean: str) -> list[tuple[int, str]]:
    """Selects given a border or background that keep the browser's arrow.

    The native arrow hugs the right border and ignores padding, so a restyled
    select must remove it (appearance: none) and draw its own.
    """
    styled: dict[tuple[tuple[str, ...], str], int] = {}
    replaced: set[tuple[tuple[str, ...], str]] = set()
    for ancestors, header, offset, own in _rule_blocks(clean):
        if header.startswith("@"):
            continue
        for part in _split_top_level(header, ","):
            selector = " ".join(_PSEUDO_RE.sub("", part).split())
            subject = re.split(r"[\s>+~]+", selector)[-1] if selector else ""
            if "react-select" in subject or not _SELECT_SUBJECT_RE.fullmatch(subject):
                continue
            key = (ancestors, selector)
            if _SELECT_ARROW_RE.search(own):
                replaced.add(key)
            if _SELECT_SURFACE_RE.search(own):
                styled.setdefault(key, offset)
    return [
        (offset, f"{key[1]} restyles a select but keeps the browser's arrow")
        for key, offset in styled.items()
        if key not in replaced
    ]


def scan_css(path: str, text: str, scale: Scale) -> list[Violation]:
    """Find color/font literals, private aliases and off-scale sizes in SCSS or CSS."""
    clean = _blank_comments(text)
    found: list[tuple[int, Violation]] = []

    def add(offset: int, rule: str, detail: str) -> None:
        found.append((offset, Violation(path, _line_of(clean, offset), rule, detail)))

    declarations = _FONT_FACE_RE.sub(lambda mo: _blanked(mo.group(0)), clean)
    for match in _AT_ARGS_RE.finditer(clean):
        end = _closing_paren(clean, match.end())
        if end == -1:
            continue
        arguments = clean[match.end():end]
        for _ in range(_color_literals(arguments)):
            add(match.start(), "color-literal", arguments.strip())
        if _FONT_NAME_RE.search(re.sub(r"--[\w-]+|\$[\w-]+", "", arguments)):
            add(match.start(), "font-literal", arguments.strip())
        declarations = declarations[:match.end()] + _blanked(arguments) + declarations[end:]
    for match in _RETURN_RE.finditer(clean):
        for _ in range(_color_literals(match.group(1))):
            add(match.start(), "color-literal", match.group(1).strip())
    for match in _PROP_RE.finditer(declarations):
        for rule, detail in _declaration_violations(match.group(1), match.group(2), scale):
            add(match.start(1), rule, detail)
    for offset, detail in _native_select_arrows(clean):
        add(offset, "native-select-arrow", detail)
    return [v for _, v in sorted(found, key=lambda pair: pair[0])]


def _arbitrary_rule(util: str, raw: str, scale: Scale) -> str | None:
    """The rule a Tailwind arbitrary value such as bg-[#fff] or text-[13.5px] breaks, if any."""
    value = raw.replace("_", " ")
    bare = _TYPE_HINT_RE.sub("", value)
    if _color_literals(value) or (util in _TW_COLOR_UTILS and bare.lower() in _NAMED_COLORS):
        return "color-literal"
    if util == "font" and not bare.isdigit() and not _font_family_allowed(bare):
        return "font-literal"
    if util == "text" and _off_scale_font(bare, scale):
        return "off-scale-font-size"
    if util.startswith("rounded") and _off_scale_radius(bare, scale):
        return "off-scale-radius"
    return None


def _js_color_literals(content: str) -> int:
    return len(_JS_HEX_RE.findall(content)) + _color_function_literals(content)


def scan_tsx(path: str, text: str, scale: Scale) -> list[Violation]:
    """Find inline styles, <style> tags and color or font literals in React and TypeScript."""
    clean = _blank_comments(text)
    found: list[tuple[int, Violation]] = []

    def add(offset: int, rule: str, detail: str) -> None:
        found.append((offset, Violation(path, _line_of(clean, offset), rule, detail)))

    rest = _STYLE_ELEMENT_RE.sub(lambda mo: "<style" + _blanked(mo.group(0)[6:]), clean)
    for match in _ARBITRARY_RE.finditer(clean):
        util = match.group("util").rsplit(":", 1)[-1]
        rule = _arbitrary_rule(util, match.group("value"), scale)
        if rule:
            add(match.start(), rule, match.group(0))
        rest = rest[:match.start()] + _blanked(match.group(0)) + rest[match.end():]
    for match in _ARBITRARY_PROP_RE.finditer(clean):
        prop, value = match.group("prop"), match.group("value").replace("_", " ")
        for rule, detail in _declaration_violations(prop, value, scale):
            add(match.start(), rule, detail)
        if prop in _COLOR_PROPS and value.lower() in _NAMED_COLORS:
            add(match.start(), "color-literal", match.group(0))
        rest = rest[:match.start()] + _blanked(match.group(0)) + rest[match.end():]
    for match in _TW_PALETTE_RE.finditer(rest):
        add(match.start(), "color-literal", match.group(0))
    for match in _JS_STRING_RE.finditer(rest):
        if _NON_COLOR_STRING_CONTEXT_RE.search(rest[max(0, match.start() - 40):match.start()]):
            continue
        for _ in range(_js_color_literals(match.group(0)[1:-1])):
            add(match.start(), "color-literal", match.group(0).strip()[:60])
    for match in _SVG_COLOR_ATTR_RE.finditer(rest):
        if match.group(2).lower() in _NAMED_COLORS:
            add(match.start(), "color-literal", match.group(0))
    for match in _JS_FONT_RE.finditer(rest):
        if not _font_family_allowed(match.group(2)):
            add(match.start(), "font-literal", match.group(0))
    for match in _STYLE_TAG_RE.finditer(rest):
        add(match.start(), "style-tag", "<style> in a component")

    original = text.split("\n")
    offset = 0
    for index, line in enumerate(rest.split("\n")):
        escaped = _ESCAPE_COMMENT in original[index] or (index > 0 and _ESCAPE_COMMENT in original[index - 1])
        if not escaped:
            for match in _INLINE_STYLE_RE.finditer(line):
                add(offset + match.start(), "inline-style", line.strip()[:60])
        offset += len(line) + 1
    return [v for _, v in sorted(found, key=lambda pair: pair[0])]


def scan_template(path: str, text: str, scale: Scale) -> list[Violation]:
    """Apply the stylesheet checks to <style> blocks in a Django template."""

    def blank(match: re.Match[str]) -> str:
        return _blanked(match.group(0))

    without_tags = _TEMPLATE_TAG_RE.sub(blank, text)
    styles: list[str] = []
    cursor = 0
    for match in _STYLE_BLOCK_RE.finditer(without_tags):
        styles.append(_blanked(without_tags[cursor:match.start(2)]))
        styles.append(match.group(2))
        cursor = match.end(2)
    styles.append(_blanked(without_tags[cursor:]))
    return scan_css(path, "".join(styles), scale)


def _scan_text(rel: str, text: str, scale: Scale) -> list[Violation]:
    suffix = rel.rsplit(".", 1)[-1]
    if suffix in ("tsx", "ts", "jsx"):
        return scan_tsx(rel, text, scale)
    if suffix == "html":
        return scan_template(rel, text, scale)
    return scan_css(rel, text, scale)


def _excluded_from_text(text: str) -> list[str]:
    """Backticked bullets under the '## Excluded paths' heading."""
    paths: list[str] = []
    in_section = False
    for line in text.splitlines():
        if line.startswith("## "):
            in_section = line.strip().lower() == "## excluded paths"
        elif in_section:
            match = re.match(r"\s*[-*]\s+`([^`]+)`", line)
            if match:
                paths.append(match.group(1))
    return paths


def parse_excluded_paths(exceptions_md: Path) -> list[str]:
    return _excluded_from_text(exceptions_md.read_text())


def compare_to_baseline(
    counts: dict[str, dict[str, int]], baseline: dict[str, dict[str, int]]
) -> list[str]:
    """Violations may never rise, and any drop must be recorded in the baseline."""
    errors = []
    for path in sorted(counts):
        for rule, count in sorted(counts[path].items()):
            allowed = baseline.get(path, {}).get(rule, 0)
            if count > allowed:
                errors.append(f"{path}: {count} {rule} violation(s), baseline allows {allowed}")
    for path in sorted(baseline):
        if path not in counts:
            errors.append(
                f"{path}: in baseline but has no violations or no longer exists; run --update-baseline"
            )
            continue
        for rule, allowed in sorted(baseline[path].items()):
            count = counts[path].get(rule, 0)
            if count < allowed:
                errors.append(
                    f"{path}: {rule} dropped from {allowed} to {count}; run --update-baseline"
                )
    return errors


def lowered_baseline(
    counts: dict[str, dict[str, int]], baseline: dict[str, dict[str, int]]
) -> dict[str, dict[str, int]]:
    """Baseline with every count capped at the current count; nothing is raised or added."""
    result: dict[str, dict[str, int]] = {}
    for path, rules in baseline.items():
        kept = {
            rule: lowered
            for rule, allowed in rules.items()
            if (lowered := min(allowed, counts.get(path, {}).get(rule, 0))) > 0
        }
        if kept:
            result[path] = kept
    return result


def _load_project_scale(root: Path = REPO_ROOT) -> Scale:
    """Merge the tokens file with a theme file: --radius* tokens live in the themes."""
    scale = Scale()
    themes = root / THEMES_REL
    for path in (themes / "_tokens.scss", themes / "_theme-dark.scss"):
        part = load_scale(path)
        scale.font_px |= part.font_px
        scale.radius |= part.radius
    return scale


def _scan_files(root: Path) -> list[Path]:
    bordercore = root / "bordercore"
    front_end = root / FRONT_END_REL
    scss = root / SCSS_REL
    files: list[Path] = []
    for pattern in ("*.scss", "*.css", "*.tsx", "*.ts", "*.jsx"):
        files += front_end.rglob(pattern)
    for pattern in ("*.scss", "*.css"):
        files += [p for p in scss.rglob(pattern) if p.relative_to(scss).parts[0] not in ("themes", "vendors")]
    template_dirs = [bordercore / "templates"]
    template_dirs += [d for d in bordercore.glob("*/templates") if d.parent.name not in _NON_APP_DIRS]
    for directory in template_dirs:
        files += directory.rglob("*.html")
    return sorted(
        path
        for path in files
        if path.is_file()
        and not path.name.endswith(_TEST_SUFFIXES)
        and "node_modules" not in path.relative_to(root).parts
    )


def collect_counts(root: Path = REPO_ROOT) -> dict[str, dict[str, int]]:
    scale = _load_project_scale(root)
    exceptions = root / EXCEPTIONS_REL
    excluded = set(parse_excluded_paths(exceptions)) if exceptions.exists() else set()
    counts: dict[str, dict[str, int]] = {}
    for path in _scan_files(root):
        rel = path.relative_to(root).as_posix()
        if rel in excluded:
            continue
        for violation in _scan_text(rel, path.read_text(), scale):
            rules = counts.setdefault(rel, {})
            rules[violation.rule] = rules.get(violation.rule, 0) + 1
    return counts


def _write_baseline(root: Path, data: dict[str, dict[str, int]]) -> None:
    path = root / BASELINE_REL
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")


def _git(repo: Path, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(["git", *args], cwd=repo, capture_output=True, text=True, check=False)


def _export_index(repo: Path, destination: Path) -> None:
    """Write the staged contents of every path the checks read into destination."""
    listing = subprocess.run(
        ["git", "ls-files", "-z", "--", *_INDEX_PATHSPECS], cwd=repo, capture_output=True, check=True
    )
    subprocess.run(
        ["git", "checkout-index", "-z", "--stdin", f"--prefix={destination}/"],
        cwd=repo,
        input=listing.stdout,
        capture_output=True,
        check=True,
    )


def baseline_growth(
    current: dict[str, dict[str, int]],
    previous: dict[str, dict[str, int]],
    excluded: list[str],
    previous_excluded: list[str],
) -> list[str]:
    """What the baseline or the excluded list gained relative to an earlier version."""
    errors = []
    for path in sorted(current):
        for rule, count in sorted(current[path].items()):
            earlier = previous.get(path, {}).get(rule)
            if earlier is None:
                errors.append(f"{path}: {rule} ({count}) was added to the baseline")
            elif count > earlier:
                errors.append(f"{path}: {rule} rose from {earlier} to {count} in the baseline")
    errors += [
        f"{path}: added to Excluded paths in {EXCEPTIONS_REL}"
        for path in sorted(set(excluded) - set(previous_excluded))
    ]
    return errors


def check_against_ref(root: Path, repo: Path, ref: str) -> list[str]:
    """Fail if the baseline or excluded list was loosened relative to ref."""
    if _git(repo, "rev-parse", "--verify", "--quiet", f"{ref}^{{commit}}").returncode != 0:
        print(f"--compare-to: {ref} does not exist; nothing to compare against")
        return []
    shown = _git(repo, "show", f"{ref}:{BASELINE_REL}")
    if shown.returncode != 0:
        print(f"--compare-to: {ref} has no {BASELINE_REL}; nothing to compare against")
        return []
    exceptions_at_ref = _git(repo, "show", f"{ref}:{EXCEPTIONS_REL}")
    previous_excluded = _excluded_from_text(exceptions_at_ref.stdout) if exceptions_at_ref.returncode == 0 else []
    baseline_path = root / BASELINE_REL
    current = json.loads(baseline_path.read_text()) if baseline_path.exists() else {}
    exceptions_path = root / EXCEPTIONS_REL
    excluded = parse_excluded_paths(exceptions_path) if exceptions_path.exists() else []
    errors = baseline_growth(current, json.loads(shown.stdout), excluded, previous_excluded)
    if errors and OVERRIDE_MARKER in _git(repo, "log", "-1", "--format=%B", "HEAD").stdout:
        print(f"--compare-to: {len(errors)} loosened entries accepted by {OVERRIDE_MARKER} override")
        return []
    return [f"{error} relative to {ref}; see design/WORKFLOW.md" for error in errors]


def _run_checks(argv: list[str], root: Path, repo: Path, compare_ref: str | None) -> int:
    counts = collect_counts(root)
    baseline_path = root / BASELINE_REL
    if "--init-baseline" in argv:
        if baseline_path.exists():
            print(f"{baseline_path} already exists; use --update-baseline to lower it")
            return 1
        _write_baseline(root, counts)
        print(f"wrote {baseline_path}")
        return 0
    baseline = json.loads(baseline_path.read_text()) if baseline_path.exists() else {}
    if "--update-baseline" in argv:
        _write_baseline(root, lowered_baseline(counts, baseline))
        baseline = json.loads(baseline_path.read_text())
    themes = root / THEMES_REL
    errors = (
        check_token_completeness(themes)
        + check_series_distinct(themes)
        + check_docs_integrity(root / TOKENS_DOC_REL, themes, page_tokens=root / PAGE_TOKENS_REL)
        + compare_to_baseline(counts, baseline)
    )
    if compare_ref is not None:
        errors += check_against_ref(root, repo, compare_ref)
    for error in errors:
        print(error)
    return 1 if errors else 0


def main(argv: list[str], root: Path = REPO_ROOT) -> int:
    compare_ref = None
    if "--compare-to" in argv:
        position = argv.index("--compare-to") + 1
        if position >= len(argv) or argv[position].startswith("--"):
            print("--compare-to needs a git ref")
            return 2
        compare_ref = argv[position]
    if "--staged" not in argv:
        return _run_checks(argv, root, root, compare_ref)
    if "--init-baseline" in argv or "--update-baseline" in argv:
        print("--staged is read-only; run baseline commands without it")
        return 2
    with tempfile.TemporaryDirectory(prefix="check-design-") as snapshot:
        _export_index(root, Path(snapshot))
        return _run_checks(argv, Path(snapshot), root, compare_ref)


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
