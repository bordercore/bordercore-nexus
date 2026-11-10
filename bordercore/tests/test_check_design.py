import importlib.util
import json
import subprocess
import sys
from pathlib import Path

import pytest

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


def _tsx(text, path="a.tsx"):
    return [v.rule for v in m.scan_tsx(path, text, SCALE)]


# React colors and fonts


def test_tsx_inline_style_is_flagged():
    assert _tsx("<div style={{color: 'var(--fg-0)'}} />") == ["inline-style"]


def test_tsx_inline_style_honors_escape_on_same_line():
    assert _tsx("<div style={{width: w}} /> // must remain inline") == []


def test_tsx_inline_style_honors_escape_on_previous_line():
    assert _tsx("// must remain inline\n<div style={{width: w}} />") == []


def test_tsx_inline_style_escape_does_not_excuse_a_color():
    assert _tsx("// must remain inline\n<div style={{color: '#ff0000'}} />") == ["color-literal"]


def test_tsx_commented_style_is_ignored():
    assert _tsx("// <div style={{width: w}} />\n{/* style={x} */}") == []


def test_tsx_inline_style_color_and_font_are_each_counted():
    rules = _tsx("<div style={{color: '#f00', fontFamily: 'Georgia'}} />")
    assert sorted(rules) == ["color-literal", "font-literal", "inline-style"]


def test_tsx_approved_font_var_passes():
    assert _tsx("const a = {fontFamily: 'var(--font-mono)'};") == []


def test_tsx_svg_color_attributes():
    assert _tsx('<circle fill="#ff0000" stroke="#00ff00" />') == ["color-literal", "color-literal"]
    assert _tsx('<stop stopColor="red" />') == ["color-literal"]
    assert _tsx('<rect fill={"blue"} />') == ["color-literal"]
    assert _tsx('<rect fill="rebeccapurple" stroke="white" />') == ["color-literal", "color-literal"]


def test_tsx_svg_safe_attribute_values():
    assert _tsx('<path fill="none" stroke="currentColor" />') == []
    assert _tsx('<path fill="url(#g)" stroke="transparent" />') == []
    assert _tsx('<path fill="var(--series-1)" />') == []


def test_tsx_component_color_prop_is_not_a_color():
    assert _tsx('<Badge color="primary" />') == []


def test_tsx_js_color_constants():
    assert _tsx('const C = "#ff0000";') == ["color-literal"]
    assert _tsx("const C = '#FFF8';") == ["color-literal"]
    assert _tsx('const C = "rgb(1, 2, 3)";') == ["color-literal"]
    assert _tsx('const C = "1px solid #ff0000";') == ["color-literal"]


def test_ts_strings_that_are_not_colors():
    assert _tsx('<a href="#add" id="#cafe-x" />') == []
    assert _tsx('document.querySelector("#face");') == []
    assert _tsx('const a = "#add-panel";') == []
    assert _tsx('const a = "see issue #12";') == []


def test_tsx_template_color_channels():
    assert _tsx("const c = `rgb(${r}, ${g}, ${b})`;") == []
    assert _tsx("const c = `hsl(${h} 70% 50%)`;") == ["color-literal"]


def test_tsx_style_tag():
    assert _tsx("<style>{`.x{color:#f00}`}</style>") == ["style-tag"]


def test_tsx_arbitrary_font():
    assert _tsx('<div className="font-[Georgia]" />') == ["font-literal"]
    assert _tsx("""<div className="font-['Comic_Sans']" />""") == ["font-literal"]
    assert _tsx('<div className="font-[550]" />') == []
    assert _tsx('<div className="font-[var(--font-mono)]" />') == []


def test_tsx_arbitrary_properties():
    assert _tsx('<div className="[color:#f00]" />') == ["color-literal"]
    assert _tsx('<div className="[color:red]" />') == ["color-literal"]
    assert _tsx('<div className="[font-family:Georgia]" />') == ["font-literal"]
    assert _tsx('<div className="[font-size:13.5px]" />') == ["off-scale-font-size"]
    assert _tsx('<div className="[border-radius:3px]" />') == ["off-scale-radius"]


def test_tsx_arbitrary_variants_are_not_properties():
    assert _tsx('<div className="[&:hover]:underline" />') == []
    assert _tsx("type T = {[key:string]: number};") == []


def test_tsx_named_arbitrary_color():
    assert _tsx('<div className="bg-[red]" />') == ["color-literal"]
    assert _tsx('<div className="text-[color:rebeccapurple]" />') == ["color-literal"]
    assert _tsx('<div className="bg-[var(--bg-1)] border-[thin]" />') == []


def test_tsx_rem_arbitrary_sizes():
    assert _tsx('<div className="text-[0.83rem] rounded-[0.2rem]" />') == [
        "off-scale-font-size",
        "off-scale-radius",
    ]


def test_tsx_tailwind_palette_utilities():
    assert _tsx('<div className="bg-red-500" />') == ["color-literal"]
    assert _tsx('<div className="hover:border-l-sky-200 text-gray-50/40" />') == [
        "color-literal",
        "color-literal",
    ]
    assert _tsx('<div className="text-white bg-black/20" />') == ["color-literal", "color-literal"]


def test_tsx_themed_utilities_pass():
    classes = (
        "bg-surface-2 text-ink-1 border-line border-line-soft border-hairline ring-accent "
        "bg-accent-soft text-ok text-warn text-danger text-favorite text-notice text-rail-head "
        "fill-series-1 stroke-stage-awake bg-stage-in-bed bg-muscle-chest bg-sidebar-active "
        "bg-transparent text-current text-ds-sm rounded-md"
    )
    assert _tsx(f'<div className="{classes}" />') == []


def test_tsx_comment_hex_is_ignored():
    assert _tsx('// const C = "#ff0000";\n/* "#00ff00" */') == []


# SCSS and CSS fonts and aliases


def test_private_alias_multi_segment():
    assert _css("a { --my-page-font: var(--font-ui); }") == ["private-alias"]
    assert _css("a { --my-card-radius: 8px; }") == ["private-alias"]
    assert _css("a { --my-card-ease: cubic-bezier(0, 0, 1, 1); }") == ["private-alias"]
    assert _css("a { --qs-card-mono: var(--font-mono); }") == ["private-alias"]


def test_private_alias_keeps_shared_token_names():
    for name in ("--font-ui", "--font-mono", "--font-display", "--text-display", "--text-display-md",
                 "--radius-lg", "--ease-out", "--radius-pill"):
        assert _css(f"a {{ {name}: var(--x); }}") == [], name


def test_private_display_property_is_not_an_alias():
    assert _css("a { --card-inner-display: none; }") == []
    assert _css("a { --panel-display: grid; }") == []


def test_font_names_in_custom_properties():
    assert "font-literal" in _css("a { --my-page-font: Georgia; }")
    assert _css('a { --font-page: "Comic Sans MS"; }') == ["font-literal"]
    assert _css("a { --heading-typeface: Georgia; }") == ["font-literal"]
    assert _css("a { --stack: Helvetica, sans-serif; }") == ["font-literal"]
    assert _css('a { --font-page: "Unknown Face"; }') == ["font-literal"]


def test_custom_property_non_font_values():
    assert "font-literal" not in _css("a { --card-font-size: var(--text-xs); }")
    assert _css("a { --font-weight: bold; }") == []
    assert _css('a { --label: "Hello"; }') == []


def test_font_family_allows_only_shared_fonts():
    assert _css("a { font-family: var(--page-serif); }") == ["font-literal"]
    assert _css("a { font-family: var(--x), Georgia; }") == ["font-literal"]
    assert _css("a { font-family: var(--font-ui), Georgia; }") == ["font-literal"]
    assert _css("a { font-family: var(--font-ui, serif); }") == ["font-literal"]
    for ok in ("var(--font-ui)", "var(--font-mono)", "var(--font-display)", "inherit", "unset"):
        assert _css(f"a {{ font-family: {ok}; }}") == [], ok


def test_font_size_custom_property_is_not_a_font_alias():
    assert _css("a { --data-table-header-font-size: 11px; }") == []
    assert _css("a { --card-header-font-weight: 600; }") == []


def test_font_family_shared_token_with_shared_fallback_passes():
    assert _css("a { font-family: var(--font-display, var(--font-ui)); }") == []


def test_font_face_descriptors_are_not_font_usage():
    assert _css('@font-face { font-family: Roboto; src: url("r.ttf"); }') == []
    assert _css('@font-face { font-family: Roboto; }\n.a { font-family: Roboto; }') == ["font-literal"]


def test_font_shorthand_allows_only_shared_fonts():
    assert _css("a { font: 600 var(--text-xs) / 1 var(--font-ui); }") == []
    assert _css("a { font: 600 12px/1 var(--page-serif); }") == ["font-literal"]
    assert _css("a { font: inherit; }") == []


def test_scss_variable_values():
    assert _css("$brand: #f00;") == ["color-literal"]
    assert _css('$serif: "Georgia";') == ["font-literal"]
    assert _css("$ok: var(--accent);") == []
    assert _css("$map: (a: #f00, b: #000);") == ["color-literal", "color-literal"]


def test_mixin_arguments():
    assert _css("a { @include glow(#f00); }") == ["color-literal"]
    assert _css("a { @include x($font: Georgia); }") == ["font-literal"]
    assert _css("a { @include x($size: 12px, $color: var(--accent)); }") == []
    assert _css("@mixin glow($c: #f00) { color: $c; }") == ["color-literal"]


def test_function_return_value():
    assert _css("@function brand() { @return #f00; }") == ["color-literal"]


def test_color_function_with_var_channel():
    assert _css("a { color: oklch(var(--l, 50%) 0.2 300deg); }") == ["color-literal"]
    assert _css("a { color: rgb(var(--r, 255) 0 0); }") == ["color-literal"]
    assert _css("a { color: rgb(var(--r) var(--g) var(--b)); }") == []
    assert _css("a { color: rgb(var(--x-1) / 12%); }") == []
    assert _css("a { color: rgba(var(--x), 0.5); }") == []
    assert _css("a { color: rgba($x, 0.5); }") == []


def test_color_function_case_insensitive():
    assert _css("a { color: RGB(1, 2, 3); }") == ["color-literal"]


def test_declaration_with_interpolation():
    assert _css("a { color: #{$x} #f00; }") == ["color-literal"]
    assert _css('a { background: linear-gradient(#{"to right"}, #f00, #0f0); }') == [
        "color-literal",
        "color-literal",
    ]
    assert _css("a { color: hsl(#{120} 50% 50%); }") == ["color-literal"]
    assert _css("a { #{$p}: #f00; }") == ["color-literal"]
    assert _css("a { width: #{$x}; }") == []


def test_interpolated_selector_is_not_a_declaration():
    assert _css(".a-#{$i}:hover { color: var(--fg-0); }") == []


def test_uppercase_property():
    assert _css("a { COLOR: #ff0000; }") == ["color-literal"]


def test_important_is_case_insensitive():
    assert _css("a { font-size: 11.5px !IMPORTANT; }") == ["off-scale-font-size"]
    assert _css("a { font-size: 11px !Important; }") == []


# Sizes in relative units and functions


def test_rem_and_em_font_size():
    assert _css("a { font-size: 0.83rem; }") == ["off-scale-font-size"]
    assert _css("a { font-size: 1.07em; }") == ["off-scale-font-size"]
    assert _css("a { font-size: 0.75rem; }") == []
    assert _css("a { font-size: 0.6875em; }") == []


def test_rem_and_em_radius():
    assert _css("a { border-radius: 0.2rem; }") == ["off-scale-radius"]
    assert _css("a { border-radius: 0.25rem; }") == []
    assert _css("a { border-radius: 0.5em 0.3em 0 0; }") == ["off-scale-radius"]


def test_rem_font_shorthand():
    assert _css("a { font: 600 0.83rem/1 var(--font-ui); }") == ["off-scale-font-size"]


def test_literal_size_functions_are_flagged():
    assert _css("a { font-size: calc(13.5px); }") == ["off-scale-font-size"]
    assert _css("a { font-size: clamp(1px, 2vw, 3px); }") == ["off-scale-font-size"]
    assert _css("a { border-radius: calc(3px); }") == ["off-scale-radius"]


def test_size_functions_with_a_token_pass():
    assert _css("a { font-size: calc(var(--text-sm) * 1.5); }") == []
    assert _css("a { font-size: clamp(var(--text-sm), 2vw, var(--text-lg)); }") == []
    assert _css("a { border-radius: calc(var(--radius) - 1px); }") == []


# File discovery, exclusions, baseline policy, staged mode


_TOKENS_SCSS = ":root {\n  --text-sm: 12px;\n}\n"
_THEME_SCSS = ':root[color-mode="dark"] {\n  --bg-0: oklch(20% 0 0);\n  --radius: 10px;\n}\n'
_TOKENS_MD = "- `--bg-0`\n- `--text-sm`\n- `--radius`\n"
_PAGE_TOKENS = 'export const T = ["--bg-0", "--text-sm", "--radius"];\n'


def _put(root: Path, rel: str, body: str) -> None:
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(body)


def _project(root: Path, excluded: tuple[str, ...] = ()) -> None:
    themes = "bordercore/static/scss/themes"
    _put(root, f"{themes}/_tokens.scss", _TOKENS_SCSS)
    _put(root, f"{themes}/_theme-dark.scss", _THEME_SCSS)
    _put(root, f"{themes}/_index.scss", "")
    _put(root, "bordercore/front-end/react/design-system/tokens.ts", _PAGE_TOKENS)
    _put(root, "design/TOKENS.md", _TOKENS_MD)
    bullets = "".join(f"- `{path}`\n" for path in excluded)
    _put(root, "design/EXCEPTIONS.md", f"# E\n\n## Excluded paths\n{bullets}")
    _put(root, "design/violations-baseline.json", "{}\n")


BAD_CSS = ".a { color: #ff0000; }\n"
GOOD_CSS = ".a { color: var(--bg-0); }\n"


@pytest.mark.parametrize(
    "rel",
    [
        "bordercore/static/scss/pages/_a.scss",
        "bordercore/static/scss/abstracts/_a.scss",
        "bordercore/static/scss/brand-new/_a.scss",
        "bordercore/static/scss/top.css",
        "bordercore/front-end/widgets/a.scss",
        "bordercore/front-end/react/a.css",
    ],
)
def test_collect_counts_covers_stylesheets(tmp_path, rel):
    _project(tmp_path)
    _put(tmp_path, rel, BAD_CSS)
    assert m.collect_counts(tmp_path) == {rel: {"color-literal": 1}}


@pytest.mark.parametrize("name", ["a.tsx", "a.ts", "a.jsx"])
def test_collect_counts_covers_scripts(tmp_path, name):
    _project(tmp_path)
    rel = f"bordercore/front-end/react/{name}"
    _put(tmp_path, rel, 'const C = "#ff0000";\n')
    assert m.collect_counts(tmp_path) == {rel: {"color-literal": 1}}


@pytest.mark.parametrize("name", ["a.test.tsx", "a.test.ts"])
def test_collect_counts_skips_test_files(tmp_path, name):
    _project(tmp_path)
    _put(tmp_path, f"bordercore/front-end/react/{name}", 'const C = "#ff0000";\n')
    assert m.collect_counts(tmp_path) == {}


@pytest.mark.parametrize("sub", ["themes", "vendors"])
def test_collect_counts_skips_themes_and_vendors(tmp_path, sub):
    _project(tmp_path)
    _put(tmp_path, f"bordercore/static/scss/{sub}/_extra.scss", BAD_CSS)
    assert m.collect_counts(tmp_path) == {}


@pytest.mark.parametrize(
    "rel",
    ["bordercore/templates/x/a.html", "bordercore/blob/templates/blob/a.html"],
)
def test_collect_counts_covers_template_style_blocks(tmp_path, rel):
    _project(tmp_path)
    _put(tmp_path, rel, "<p>#fff</p>\n<style>\n.a { color: #ff0000; }\n</style>\n")
    assert m.collect_counts(tmp_path) == {rel: {"color-literal": 1}}


def test_template_markup_outside_style_is_ignored(tmp_path):
    _project(tmp_path)
    _put(tmp_path, "bordercore/templates/a.html", '<div class="a" data-c="#ff0000"></div>\n')
    assert m.collect_counts(tmp_path) == {}


def test_template_style_reports_real_line():
    found = m.scan_template("a.html", "<p>x</p>\n\n<style>\n.a { color: #f00; }\n</style>", SCALE)
    assert [(v.rule, v.line) for v in found] == [("color-literal", 4)]


def test_template_tags_inside_style_do_not_confuse_the_scan():
    text = "<style>\n{% if a %}\n.a { color: {{ c }}; font-size: 11px; }\n{% endif %}\n</style>"
    assert m.scan_template("a.html", text, SCALE) == []


def test_node_modules_templates_are_ignored(tmp_path):
    _project(tmp_path)
    _put(tmp_path, "bordercore/node_modules/pkg/templates/a.html", f"<style>{BAD_CSS}</style>")
    assert m.collect_counts(tmp_path) == {}


def test_exclusion_is_exact_path(tmp_path):
    bad = "bordercore/static/scss/pages/_bad.scss"
    _project(tmp_path, excluded=(bad,))
    _put(tmp_path, bad, BAD_CSS)
    assert m.collect_counts(tmp_path) == {}


def test_directory_bullet_excludes_nothing(tmp_path):
    bad = "bordercore/static/scss/pages/_bad.scss"
    _project(tmp_path, excluded=("bordercore/static/scss/pages",))
    _put(tmp_path, bad, BAD_CSS)
    assert m.collect_counts(tmp_path) == {bad: {"color-literal": 1}}
    _project(tmp_path, excluded=("bordercore/static/scss/pages/",))
    assert m.collect_counts(tmp_path) == {bad: {"color-literal": 1}}


def test_real_exclusions_are_files_that_still_work():
    excluded = m.parse_excluded_paths(REPO_ROOT / "design" / "EXCEPTIONS.md")
    assert excluded
    counts = m.collect_counts()
    for rel in excluded:
        assert (REPO_ROOT / rel).is_file(), rel
        assert rel not in counts, rel


def _git(root: Path, *args: str) -> None:
    subprocess.run(
        ["git", "-c", "user.name=t", "-c", "user.email=t@example.com", "-c", "commit.gpgsign=false", *args],
        cwd=root,
        check=True,
        capture_output=True,
    )


@pytest.fixture
def repo(tmp_path, monkeypatch):
    for name in ("GIT_DIR", "GIT_INDEX_FILE", "GIT_WORK_TREE", "GIT_PREFIX"):
        monkeypatch.delenv(name, raising=False)
    root = tmp_path / "repo"
    root.mkdir()
    _project(root)
    _put(root, "bordercore/static/scss/pages/_a.scss", GOOD_CSS)
    _git(root, "init", "-q")
    _git(root, "add", ".")
    _git(root, "commit", "-q", "-m", "Initial")
    return root


PAGE = "bordercore/static/scss/pages/_a.scss"
BASELINE = "design/violations-baseline.json"
EXCEPTIONS = "design/EXCEPTIONS.md"


def test_staged_flags_violation_fixed_in_working_tree(repo, capsys):
    _put(repo, PAGE, BAD_CSS)
    _git(repo, "add", PAGE)
    _put(repo, PAGE, GOOD_CSS)
    assert m.main(["--staged"], root=repo) == 1
    assert "color-literal" in capsys.readouterr().out


def test_staged_ignores_unstaged_work(repo):
    _put(repo, PAGE, BAD_CSS)
    _put(repo, "bordercore/static/scss/pages/_untracked.scss", BAD_CSS)
    assert m.main(["--staged"], root=repo) == 0
    assert m.main([], root=repo) == 1


def test_staged_uses_staged_baseline(repo):
    _put(repo, PAGE, BAD_CSS)
    _put(repo, BASELINE, json.dumps({PAGE: {"color-literal": 1}}))
    _git(repo, "add", PAGE)
    assert m.main(["--staged"], root=repo) == 1
    _git(repo, "add", BASELINE)
    assert m.main(["--staged"], root=repo) == 0


def test_staged_uses_staged_tokens(repo):
    tokens = "bordercore/static/scss/themes/_tokens.scss"
    _put(repo, PAGE, ".a { font-size: 12px; }\n")
    _git(repo, "add", PAGE)
    assert m.main(["--staged"], root=repo) == 0
    _put(repo, tokens, ":root {\n  --text-sm: 14px;\n}\n")
    assert m.main(["--staged"], root=repo) == 0
    _git(repo, "add", tokens)
    assert m.main(["--staged"], root=repo) == 1


def test_staged_deletion_of_baselined_file_needs_update(repo):
    _put(repo, PAGE, BAD_CSS)
    _put(repo, BASELINE, json.dumps({PAGE: {"color-literal": 1}}))
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "Add")
    _git(repo, "rm", "-q", PAGE)
    assert m.main(["--staged"], root=repo) == 1


def _with_baseline(repo: Path, baseline: dict) -> None:
    _put(repo, PAGE, BAD_CSS * max(baseline.get(PAGE, {}).get("color-literal", 0), 1))
    _put(repo, BASELINE, json.dumps(baseline))
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "Baseline")


def test_compare_clean_passes(repo):
    _with_baseline(repo, {PAGE: {"color-literal": 2}})
    assert m.main(["--compare-to", "HEAD"], root=repo) == 0


def test_compare_rejects_raised_count(repo, capsys):
    _with_baseline(repo, {PAGE: {"color-literal": 2}})
    _put(repo, PAGE, BAD_CSS * 3)
    _put(repo, BASELINE, json.dumps({PAGE: {"color-literal": 3}}))
    assert m.main(["--compare-to", "HEAD"], root=repo) == 1
    assert "rose" in capsys.readouterr().out


def test_compare_rejects_new_entry(repo, capsys):
    _with_baseline(repo, {PAGE: {"color-literal": 1}})
    other = "bordercore/static/scss/pages/_b.scss"
    _put(repo, other, BAD_CSS)
    _put(repo, BASELINE, json.dumps({PAGE: {"color-literal": 1}, other: {"color-literal": 1}}))
    assert m.main(["--compare-to", "HEAD"], root=repo) == 1
    assert other in capsys.readouterr().out


def test_compare_rejects_new_rule_for_existing_entry(repo):
    _with_baseline(repo, {PAGE: {"color-literal": 1}})
    _put(repo, PAGE, BAD_CSS + ".b { border-radius: 3px; }\n")
    _put(repo, BASELINE, json.dumps({PAGE: {"color-literal": 1, "off-scale-radius": 1}}))
    assert m.main(["--compare-to", "HEAD"], root=repo) == 1


def test_compare_rejects_new_exclusion(repo, capsys):
    other = "bordercore/static/scss/pages/_b.scss"
    _put(repo, other, BAD_CSS)
    _put(repo, EXCEPTIONS, f"# E\n\n## Excluded paths\n- `{other}`\n")
    assert m.main(["--compare-to", "HEAD"], root=repo) == 1
    assert other in capsys.readouterr().out


def test_compare_accepts_lower_count(repo):
    _with_baseline(repo, {PAGE: {"color-literal": 2}})
    _put(repo, PAGE, BAD_CSS)
    _put(repo, BASELINE, json.dumps({PAGE: {"color-literal": 1}}))
    assert m.main(["--compare-to", "HEAD"], root=repo) == 0


def test_compare_honors_override_in_head_message(repo, capsys):
    _with_baseline(repo, {PAGE: {"color-literal": 1}})
    _put(repo, PAGE, BAD_CSS * 2)
    _put(repo, BASELINE, json.dumps({PAGE: {"color-literal": 2}}))
    _git(repo, "add", ".")
    _git(repo, "commit", "-q", "-m", "Raise it\n\n[design-baseline-override]")
    assert m.main(["--compare-to", "HEAD~1"], root=repo) == 0
    assert "override" in capsys.readouterr().out


def test_compare_requires_override_on_head_not_older(repo):
    _with_baseline(repo, {PAGE: {"color-literal": 1}})
    _git(repo, "commit", "-q", "--allow-empty", "-m", "Old\n\n[design-baseline-override]")
    _git(repo, "commit", "-q", "--allow-empty", "-m", "Newer")
    _put(repo, PAGE, BAD_CSS * 2)
    _put(repo, BASELINE, json.dumps({PAGE: {"color-literal": 2}}))
    assert m.main(["--compare-to", "HEAD"], root=repo) == 1


def test_compare_detects_delete_and_reinit(repo):
    _with_baseline(repo, {PAGE: {"color-literal": 1}})
    _put(repo, PAGE, BAD_CSS * 2)
    (repo / BASELINE).unlink()
    assert m.main(["--init-baseline"], root=repo) == 0
    assert m.main(["--compare-to", "HEAD"], root=repo) == 1


def test_compare_missing_ref_is_not_an_error(repo, capsys):
    assert m.main(["--compare-to", "HEAD~1"], root=repo) == 0
    assert "HEAD~1" in capsys.readouterr().out


def test_compare_ref_without_baseline_file_is_not_an_error(repo, capsys):
    _git(repo, "rm", "-q", BASELINE)
    _git(repo, "commit", "-q", "-m", "Drop")
    _put(repo, BASELINE, "{}\n")
    assert m.main(["--compare-to", "HEAD"], root=repo) == 0
    capsys.readouterr()


def test_compare_needs_a_ref_argument(repo):
    assert m.main(["--compare-to"], root=repo) == 2


def test_staged_rejects_baseline_writes(repo):
    assert m.main(["--staged", "--update-baseline"], root=repo) == 2


def _select_rules(text):
    return [v.rule for v in m.scan_css("a.scss", text, SCALE) if v.rule == "native-select-arrow"]


@pytest.mark.parametrize(
    "text",
    [
        ".x select {\n  border: 1px solid var(--line);\n}",
        ".x-filter-select {\n  background: var(--bg-2);\n}",
        ".x select {\n  appearance: auto;\n  background-color: var(--bg-2);\n}",
        ".x select {\n  @extend %x-input-base;\n}",
        # Removing the arrow for one parent says nothing about another.
        ".a select {\n  border: 1px solid var(--line);\n}\n.b select {\n  appearance: none;\n}",
    ],
)
def test_styled_select_keeping_native_arrow_is_flagged(text):
    assert _select_rules(text) == ["native-select-arrow"]


@pytest.mark.parametrize(
    "text",
    [
        ".x select {\n  border: 1px solid var(--line);\n  appearance: none;\n}",
        ".x select {\n  background: var(--bg-2);\n  @include refined-select-chevron;\n}",
        ".f {\n  input,\n  select {\n    border: 1px solid var(--line);\n  }\n\n"
        "  select {\n    appearance: none;\n  }\n}",
        ".x select {\n  color: inherit;\n  border: none;\n  background: transparent;\n}",
        ".x select:focus {\n  border-color: var(--accent);\n}",
        ".x-select-wrap {\n  border: 1px solid var(--line);\n}",
        ".x select option {\n  background: var(--bg-2);\n}",
        ".react-select__control {\n  border: 1px solid var(--line);\n}",
        ".x input {\n  border: 1px solid var(--line);\n}",
    ],
)
def test_select_with_own_arrow_or_no_surface_passes(text):
    assert _select_rules(text) == []
