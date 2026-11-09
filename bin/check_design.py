#!/usr/bin/env python3
"""Design-system checks for Bordercore. Standard library only: no Django, no database."""

from __future__ import annotations

import json
import re
import sys
from dataclasses import dataclass, field
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
THEMES_DIR = REPO_ROOT / "bordercore" / "static" / "scss" / "themes"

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


SCSS_DIR = REPO_ROOT / "bordercore" / "static" / "scss"
REACT_DIR = REPO_ROOT / "bordercore" / "front-end" / "react"
SCAN_SCSS_DIRS = ("pages", "components", "layout")
EXCEPTIONS_PATH = REPO_ROOT / "design" / "EXCEPTIONS.md"
BASELINE_PATH = REPO_ROOT / "design" / "violations-baseline.json"
TOKENS_DOC_PATH = REPO_ROOT / "design" / "TOKENS.md"
PAGE_TOKENS_PATH = REACT_DIR / "design-system" / "tokens.ts"

# A declaration may end at ";" or at the closing "}" and may span lines.
_PROP_RE = re.compile(r"(?<![\w$-])(--[\w-]+|[a-z-]+)\s*:\s*([^;{}]*)(?=[;}])")
_COLOR_FUNCS = r"(?:oklch|oklab|lab|lch|hwb|rgba?|hsla?)"
_HEX_RE = re.compile(r"#[0-9a-fA-F]{3,8}\b")
_COLOR_FN_RE = re.compile(rf"\b{_COLOR_FUNCS}\(\s*(?!var\(|\$|#\{{)")
# A private alias re-declares a shared token (font, easing, type step, radius) under a page prefix.
# Canonical shared tokens (--font-*, --text-*, --radius-*, --ease-*) are not aliases.
_PRIVATE_ALIAS_RE = re.compile(
    r"^--(?!(?:font|text|radius|ease)-)[a-z0-9]+-"
    r"(font(-[a-z]+)?|display|mono|sans|ease(-[a-z]+)?|t-[a-z]+|radius(-[a-z]+)?)$"
)
_FONT_SIZE_PX_RE = re.compile(r"(?<![\w./-])(\d*\.?\d+)px\b")
_RADIUS_PROPS_RE = re.compile(r"border(-(top|bottom|start|end)-(left|right|start|end))?-radius")
_CSS_KEYWORDS = {"inherit", "initial", "unset", "revert"}


def _blank_comments(text: str) -> str:
    """Replace comments and url(...) contents with spaces, keeping every newline."""

    def blank(match: re.Match[str]) -> str:
        return re.sub(r"[^\n]", " ", match.group(0))

    text = re.sub(r"/\*.*?\*/", blank, text, flags=re.DOTALL)
    text = re.sub(r"(?<![^\s])//[^\n]*", blank, text)
    return re.sub(r"url\(([^)]*)\)", lambda mo: "url(" + re.sub(r"[^\n]", " ", mo.group(1)) + ")", text)


def _line_of(text: str, offset: int) -> int:
    return text.count("\n", 0, offset) + 1


def _color_literals(value: str) -> int:
    return len(_HEX_RE.findall(value)) + len(_COLOR_FN_RE.findall(value))


def _px(value: str) -> float | None:
    match = re.fullmatch(r"(\d*\.?\d+)px", value.strip())
    return float(match.group(1)) if match else None


def _off_scale_radius(value: str, scale: Scale) -> list[str]:
    if "(" in value:
        return []
    bad = []
    for token in re.split(r"[\s/]+", value.strip()):
        if re.fullmatch(r"\d*\.?\d+px", token) and float(token[:-2]) != 0 and token not in scale.radius:
            bad.append(token)
    return bad


def scan_css(path: str, text: str, scale: Scale) -> list[Violation]:
    """Find color/font literals, private aliases and off-scale sizes in SCSS or CSS."""
    clean = _blank_comments(text)
    found: list[tuple[int, Violation]] = []

    def add(offset: int, rule: str, detail: str) -> None:
        found.append((offset, Violation(path, _line_of(clean, offset), rule, detail)))

    for match in _PROP_RE.finditer(clean):
        prop = match.group(1)
        value = re.sub(r"\s*!important\s*$", "", match.group(2).strip())
        start = match.start(1)
        if prop.startswith("--") and _PRIVATE_ALIAS_RE.match(prop):
            add(start, "private-alias", f"{prop} re-declares a shared token")
        for _ in range(_color_literals(value)):
            add(start, "color-literal", f"{prop}: {value}")
        if prop in ("font-family", "font") and value not in _CSS_KEYWORDS and "var(" not in value:
            add(start, "font-literal", f"{prop}: {value}")
        size = None
        if prop == "font-size":
            size = _px(value)
        elif prop == "font":
            sized = _FONT_SIZE_PX_RE.search(value)
            size = float(sized.group(1)) if sized else None
        if size is not None and size not in scale.font_px:
            add(start, "off-scale-font-size", f"{prop}: {value}")
        if _RADIUS_PROPS_RE.fullmatch(prop):
            for token in _off_scale_radius(value, scale):
                add(start, "off-scale-radius", f"{prop}: {token}")
    return [v for _, v in sorted(found, key=lambda pair: pair[0])]


_ARBITRARY_RE = re.compile(r"(?P<util>[\w:-]*?[a-z]+)-\[(?P<value>[^\]\s]+)\]")


def scan_tsx(path: str, text: str, scale: Scale) -> list[Violation]:
    """Find Tailwind arbitrary values (bg-[#fff], text-[13.5px], rounded-[3px])."""
    found = []
    for match in _ARBITRARY_RE.finditer(text):
        util, value = match.group("util").rsplit(":", 1)[-1], match.group("value")
        line = _line_of(text, match.start())
        if _color_literals(value):
            found.append(Violation(path, line, "color-literal", match.group(0)))
        elif util == "text" and (size := _px(value)) is not None and size not in scale.font_px:
            found.append(Violation(path, line, "off-scale-font-size", match.group(0)))
        elif util.startswith("rounded") and _off_scale_radius(value, scale):
            found.append(Violation(path, line, "off-scale-radius", match.group(0)))
    return found


def parse_excluded_paths(exceptions_md: Path) -> list[str]:
    """Backticked bullets under the '## Excluded paths' heading."""
    paths: list[str] = []
    in_section = False
    for line in exceptions_md.read_text().splitlines():
        if line.startswith("## "):
            in_section = line.strip().lower() == "## excluded paths"
        elif in_section:
            match = re.match(r"\s*[-*]\s+`([^`]+)`", line)
            if match:
                paths.append(match.group(1))
    return paths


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


def _load_project_scale() -> Scale:
    """Merge the tokens file with a theme file: --radius* tokens live in the themes."""
    scale = Scale()
    for path in (THEMES_DIR / "_tokens.scss", THEMES_DIR / "_theme-dark.scss"):
        part = load_scale(path)
        scale.font_px |= part.font_px
        scale.radius |= part.radius
    return scale


def _is_excluded(rel: str, excluded: list[str]) -> bool:
    return any(rel == p or rel.startswith(p.rstrip("/") + "/") for p in excluded)


def _scan_files() -> list[Path]:
    files: list[Path] = []
    for name in SCAN_SCSS_DIRS:
        files += (SCSS_DIR / name).rglob("*.scss")
    files += REACT_DIR.rglob("*.css")
    files += REACT_DIR.rglob("*.tsx")
    return sorted(files)


def collect_counts() -> dict[str, dict[str, int]]:
    scale = _load_project_scale()
    excluded = parse_excluded_paths(EXCEPTIONS_PATH) if EXCEPTIONS_PATH.exists() else []
    counts: dict[str, dict[str, int]] = {}
    for path in _scan_files():
        rel = path.relative_to(REPO_ROOT).as_posix()
        if _is_excluded(rel, excluded):
            continue
        scan = scan_tsx if path.suffix == ".tsx" else scan_css
        for violation in scan(rel, path.read_text(), scale):
            rules = counts.setdefault(rel, {})
            rules[violation.rule] = rules.get(violation.rule, 0) + 1
    return counts


def _write_baseline(data: dict[str, dict[str, int]]) -> None:
    BASELINE_PATH.parent.mkdir(parents=True, exist_ok=True)
    BASELINE_PATH.write_text(json.dumps(data, indent=2, sort_keys=True) + "\n")


def main(argv: list[str]) -> int:
    counts = collect_counts()
    if "--init-baseline" in argv:
        if BASELINE_PATH.exists():
            print(f"{BASELINE_PATH} already exists; use --update-baseline to lower it")
            return 1
        _write_baseline(counts)
        print(f"wrote {BASELINE_PATH}")
        return 0
    baseline = json.loads(BASELINE_PATH.read_text()) if BASELINE_PATH.exists() else {}
    if "--update-baseline" in argv:
        _write_baseline(lowered_baseline(counts, baseline))
        baseline = json.loads(BASELINE_PATH.read_text())
    errors = (
        check_token_completeness(THEMES_DIR)
        + check_series_distinct(THEMES_DIR)
        + check_docs_integrity(TOKENS_DOC_PATH, THEMES_DIR, page_tokens=PAGE_TOKENS_PATH)
        + compare_to_baseline(counts, baseline)
    )
    for error in errors:
        print(error)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
