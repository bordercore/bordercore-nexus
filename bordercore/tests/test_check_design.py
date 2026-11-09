import importlib.util
import sys
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[2]
THEMES_DIR = REPO_ROOT / "bordercore" / "static" / "scss" / "themes"

_spec = importlib.util.spec_from_file_location("check_design", REPO_ROOT / "bin" / "check_design.py")
assert _spec is not None and _spec.loader is not None
m = importlib.util.module_from_spec(_spec)
sys.modules["check_design"] = m  # dataclasses resolves string annotations via sys.modules
_spec.loader.exec_module(m)


def _write(directory: Path, name: str, body: str) -> None:
    (directory / name).write_text(body)


def test_completeness_flags_token_missing_from_one_theme(tmp_path):
    _write(tmp_path, "_theme-a.scss", ':root[color-mode="a"] {\n  --x: 1;\n}\n')
    _write(tmp_path, "_theme-b.scss", ':root[color-mode="b"] {\n  --y: 1;\n}\n')
    _write(tmp_path, "_index.scss", "")
    errors = m.check_token_completeness(tmp_path)
    x_errors = [e for e in errors if "--x" in e]
    assert len(x_errors) == 1
    assert "theme-b" in x_errors[0]


def test_completeness_accepts_root_fallback(tmp_path):
    _write(tmp_path, "_theme-a.scss", ':root[color-mode="a"] {\n  --x: 1;\n}\n')
    _write(tmp_path, "_theme-b.scss", ':root[color-mode="b"] {\n  --z: 2;\n}\n')
    _write(tmp_path, "_index.scss", ":root {\n  --x: 1;\n  --z: 2;\n}\n")
    assert m.check_token_completeness(tmp_path) == []


def test_series_distinct_flags_close_hues(tmp_path):
    _write(
        tmp_path,
        "_theme-a.scss",
        ':root[color-mode="a"] {\n'
        "  --series-1: oklch(70% 0.15 278deg);\n"
        "  --series-2: oklch(70% 0.15 265deg);\n"
        "}\n",
    )
    assert len(m.check_series_distinct(tmp_path)) == 1


def test_series_distinct_is_circular(tmp_path):
    _write(
        tmp_path,
        "_theme-a.scss",
        ':root[color-mode="a"] {\n'
        "  --series-1: oklch(70% 0.15 355deg);\n"
        "  --series-2: oklch(70% 0.15 5deg);\n"
        "}\n",
    )
    assert len(m.check_series_distinct(tmp_path)) == 1


def test_load_scale_reads_px_values(tmp_path):
    tokens = tmp_path / "_tokens.scss"
    tokens.write_text(":root {\n  --text-sm: 12px;\n  --radius-md: 8px;\n}\n")
    scale = m.load_scale(tokens)
    assert scale.font_px == {12.0}
    assert "8px" in scale.radius


def test_real_themes_are_complete():
    assert m.check_token_completeness(THEMES_DIR) == []


def test_real_series_are_distinct():
    assert m.check_series_distinct(THEMES_DIR) == []
