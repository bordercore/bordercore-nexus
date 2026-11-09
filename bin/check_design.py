#!/usr/bin/env python3
"""Design-system checks for Bordercore. Standard library only: no Django, no database."""

from __future__ import annotations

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


def _root_blocks(text: str) -> list[str]:
    """Return the bodies of bare ``:root { ... }`` blocks (no attribute selector)."""
    text = _strip_comments(text)
    bodies = []
    for match in re.finditer(r":root\s*\{", text):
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


@dataclass
class Scale:
    font_px: set[float] = field(default_factory=set)
    radius: set[str] = field(default_factory=set)


def load_scale(tokens_path: Path) -> Scale:
    """Read the type-size and radius scales from one tokens file."""
    scale = Scale()
    for body in _root_blocks(tokens_path.read_text()):
        for name, value in _DECL_RE.findall(body):
            value = value.strip()
            if name.startswith("--text-"):
                match = re.fullmatch(r"([\d.]+)px", value)
                if match:
                    scale.font_px.add(float(match.group(1)))
            elif name.startswith("--radius-") and re.fullmatch(r"[\d.]+px", value):
                scale.radius.add(value)
    return scale


def main() -> int:
    errors = check_token_completeness(THEMES_DIR) + check_series_distinct(THEMES_DIR)
    for error in errors:
        print(error)
    return 1 if errors else 0


if __name__ == "__main__":
    sys.exit(main())
