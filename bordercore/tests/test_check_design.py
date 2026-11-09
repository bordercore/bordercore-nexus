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


SCALE = m.Scale(font_px={11.0, 12.0, 13.0}, radius={"4px", "8px", "10px"})


def _css(text):
    return [v.rule for v in m.scan_css("a.scss", text, SCALE)]


def test_hex_is_color_literal():
    assert _css("a { color: #ff0000; }") == ["color-literal"]


def test_oklch_rgb_hsl_literals():
    assert _css("a { color: oklch(70% 0.1 20); }") == ["color-literal"]
    assert _css("a { color: rgb(1, 2, 3); }") == ["color-literal"]
    assert _css("a { color: hsl(10 20% 30%); }") == ["color-literal"]


def test_color_in_var_fallback():
    assert _css("a { color: var(--x, #fff); }") == ["color-literal"]


def test_rgb_of_var_is_not_literal():
    assert _css("a { color: rgb(var(--x) / 12%); }") == []


def test_comments_ignored():
    assert _css("// #fff\n/* #000\n #111 */ a { color: var(--fg-0); }") == []


def test_non_color_hashes_ignored():
    assert _css("#abc { fill: url(#abc); width: #{$x}; }") == []


def test_multiline_font_shorthand():
    found = m.scan_css("a.scss", "a {\n font:\n 600 12px/1 Georgia,\n serif;\n}", SCALE)
    assert [v.rule for v in found] == ["font-literal"]
    assert found[0].line == 2


def test_font_var_allowed():
    assert _css("a { font-family: var(--font-ui); }") == []


def test_private_font_alias():
    assert _css("a { --ex-font-display: var(--font-ui); }") == ["private-alias"]


def test_private_ease_alias():
    assert _css("a { --qs-ease: x; }") == ["private-alias"]


def test_page_specific_prop_allowed():
    assert _css("a { --size: 170px; }") == []


def test_off_scale_font_size():
    assert _css("a { font-size: 11.5px; }") == ["off-scale-font-size"]
    assert _css("a { font-size: 11px; }") == []
    assert _css("a { font-size: clamp(1px, 2vw, 3px); }") == []


def test_important_does_not_bypass_checks():
    assert _css("a { font-size: 11.5px !important; }") == ["off-scale-font-size"]
    assert _css("a { font-size: 11px !important; }") == []
    assert _css("a { border-radius: 5px !important; }") == ["off-scale-radius"]
    assert _css("a { font-family: Georgia !important; }") == ["font-literal"]


def test_font_shorthand_size_checked():
    assert _css("a { font: 600 11.5px/1 var(--font-ui); }") == ["off-scale-font-size"]


def test_off_scale_radius():
    assert _css("a { border-radius: 5px; }") == ["off-scale-radius"]
    assert _css("a { border-radius: 8px; }") == []
    assert _css("a { border-radius: 50%; }") == []
    assert _css("a { border-radius: 0; }") == []
    assert _css("a { border-radius: var(--radius); }") == []
    assert _css("a { border-radius: 4px 4px 0 0; }") == []
    assert _css("a { border-radius: 4px 5px 0 0; }") == ["off-scale-radius"]


def test_tsx_arbitrary_values():
    found = m.scan_tsx("a.tsx", 'className="bg-[#fff] text-[13.5px] rounded-[3px]"', SCALE)
    assert [v.rule for v in found] == ["color-literal", "off-scale-font-size", "off-scale-radius"]


def test_excluded_paths_parsed(tmp_path):
    md = tmp_path / "EXCEPTIONS.md"
    md.write_text("# X\n\n## Excluded paths\n- `a/b.css`\n\n## Other\n- `c.css`\n")
    assert m.parse_excluded_paths(md) == ["a/b.css"]


def test_baseline_rise_fails():
    assert len(m.compare_to_baseline({"a": {"r": 3}}, {"a": {"r": 2}})) == 1


def test_new_file_with_violation_fails():
    assert len(m.compare_to_baseline({"new": {"r": 1}}, {})) == 1


def test_lowered_count_must_update_baseline():
    errors = m.compare_to_baseline({"a": {"r": 1}}, {"a": {"r": 2}})
    assert len(errors) == 1
    assert "--update-baseline" in errors[0]


def test_deleted_file_is_stale():
    assert len(m.compare_to_baseline({}, {"gone": {"r": 1}})) == 1


def test_lowered_baseline_never_raises_or_adds():
    assert m.lowered_baseline({"a": {"r": 5}, "b": {"r": 1}}, {"a": {"r": 2}}) == {"a": {"r": 2}}


def _docs_fixture(tmp_path: Path, documented: list[str]) -> Path:
    _write(tmp_path, "_theme-a.scss", ':root[color-mode="a"] {\n  --bg-0: #000;\n  --fg-0: #fff;\n}\n')
    md = tmp_path / "TOKENS.md"
    md.write_text("# Tokens\n\n" + "\n".join(f"- `{name}`: meaning" for name in documented) + "\n")
    return md


def test_docs_flags_undocumented_token(tmp_path):
    errors = m.check_docs_integrity(_docs_fixture(tmp_path, ["--bg-0"]), tmp_path)
    assert len(errors) == 1
    assert "--fg-0" in errors[0]


def test_docs_flags_token_missing_from_scss(tmp_path):
    errors = m.check_docs_integrity(_docs_fixture(tmp_path, ["--bg-0", "--fg-0", "--gone"]), tmp_path)
    assert len(errors) == 1
    assert "--gone" in errors[0]


def test_docs_flags_token_missing_from_page(tmp_path):
    page = tmp_path / "tokens.ts"
    page.write_text('export const TOKENS = ["--bg-0"];\n')
    errors = m.check_docs_integrity(_docs_fixture(tmp_path, ["--bg-0", "--fg-0"]), tmp_path, page)
    assert len(errors) == 1
    assert "--fg-0" in errors[0]


def test_load_scale_reads_theme_scoped_radius(tmp_path):
    _write(tmp_path, "_theme-dark.scss", ':root[color-mode="dark"] {\n  --radius: 10px;\n  --radius-lg: 14px;\n}\n')
    scale = m.load_scale(tmp_path / "_theme-dark.scss")
    assert "10px" in scale.radius
    assert "14px" in scale.radius


def test_theme_scoped_token_is_not_a_root_fallback(tmp_path):
    _write(tmp_path, "_theme-a.scss", ':root[color-mode="a"] {\n  --x: 1;\n}\n')
    _write(tmp_path, "_theme-b.scss", ':root[color-mode="b"] {\n  --y: 1;\n}\n')
    _write(tmp_path, "_index.scss", ':root[color-mode="a"] {\n  --x: 1;\n}\n')
    assert any("--x" in e for e in m.check_token_completeness(tmp_path))


def test_real_docs_match():
    assert m.check_docs_integrity(REPO_ROOT / "design" / "TOKENS.md", THEMES_DIR) == []
