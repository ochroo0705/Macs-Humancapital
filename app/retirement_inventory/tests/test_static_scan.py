from retirement_inventory.paths import APP, rel
from retirement_inventory.static_scan import StaticRow, collect_static


def _write(path, text=""):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


def _by_path(rows):
    return {row.path: row for row in rows}


def test_template_reference_single_quotes(tmp_path):
    _write(tmp_path / "static" / "js" / "a.js", "console.log(1);")
    _write(
        tmp_path / "x" / "templates" / "x" / "page.html",
        "<script src=\"{% static 'js/a.js' %}\"></script>",
    )
    rows = _by_path(collect_static(tmp_path))
    row = rows["js/a.js"]
    assert row.kind == "js"
    assert any(ref.endswith("x/templates/x/page.html") for ref in row.template_refs)


def test_template_reference_double_quotes(tmp_path):
    _write(tmp_path / "static" / "js" / "d.js", "")
    _write(
        tmp_path / "x" / "templates" / "x" / "page.html",
        '<script src="{% static "js/d.js" %}"></script>',
    )
    row = _by_path(collect_static(tmp_path))["js/d.js"]
    assert any(ref.endswith("x/templates/x/page.html") for ref in row.template_refs)


def test_unreferenced_file_has_empty_reference_tuples(tmp_path):
    _write(tmp_path / "static" / "css" / "b.css", "body{}")
    row = _by_path(collect_static(tmp_path))["css/b.css"]
    assert row.kind == "css"
    assert row.template_refs == ()
    assert row.settings_refs == ()
    assert row.web_refs == ()


def test_settings_reference_is_found(tmp_path):
    _write(tmp_path / "static" / "js" / "c.js", "")
    _write(
        tmp_path / "config" / "settings.py",
        "STYLES = []\nSCRIPTS = [lambda request: static(\"js/c.js\")]\n",
    )
    row = _by_path(collect_static(tmp_path))["js/c.js"]
    assert len(row.settings_refs) == 1
    assert row.settings_refs[0].endswith("config/settings.py:2")


def test_web_reference_is_found(tmp_path):
    _write(tmp_path / "static" / "js" / "e.js", "")
    web_src = tmp_path / "web" / "src"
    _write(web_src / "main.tsx", "import '/static/js/e.js';\n")
    row = _by_path(collect_static(tmp_path, web_src=web_src))["js/e.js"]
    assert any(ref.endswith("web/src/main.tsx") for ref in row.web_refs)


def test_node_modules_is_skipped(tmp_path):
    _write(tmp_path / "static" / "node_modules" / "pkg" / "index.js", "")
    _write(tmp_path / "static" / "js" / "f.js", "")
    paths = [row.path for row in collect_static(tmp_path)]
    assert paths == ["js/f.js"]


def test_rows_are_structured(tmp_path):
    _write(tmp_path / "static" / "js" / "g.js", "")
    rows = collect_static(tmp_path)
    assert all(isinstance(row, StaticRow) for row in rows)


def test_real_tree_motion_js_is_used_by_base_template():
    row = _by_path(collect_static())["js/motion.js"]
    assert rel(APP / "templates" / "base.html") in row.template_refs


def test_css_url_to_relative_font_marks_font_referenced(tmp_path):
    _write(tmp_path / "static" / "vendor" / "golos" / "Golos.woff2", "")
    _write(
        tmp_path / "static" / "css" / "input.css",
        "@font-face{src:url(../vendor/golos/Golos.woff2) format('woff2')}",
    )
    row = _by_path(collect_static(tmp_path))["vendor/golos/Golos.woff2"]
    assert any(ref.endswith("static/css/input.css") for ref in row.static_refs)


def test_css_quoted_url_is_resolved(tmp_path):
    _write(tmp_path / "static" / "vendor" / "f.woff2", "")
    _write(tmp_path / "static" / "css" / "q.css", 'a{src:url("../vendor/f.woff2?v=2")}')
    row = _by_path(collect_static(tmp_path))["vendor/f.woff2"]
    assert any(ref.endswith("static/css/q.css") for ref in row.static_refs)


def test_es_module_import_and_new_url_are_resolved(tmp_path):
    _write(tmp_path / "static" / "js" / "main.mjs", 'import { a } from "./lib.js";\nconst w = new URL("./worker.js", import.meta.url);\n')
    _write(tmp_path / "static" / "js" / "lib.js", "")
    _write(tmp_path / "static" / "js" / "worker.js", "")
    rows = _by_path(collect_static(tmp_path))
    assert any(ref.endswith("static/js/main.mjs") for ref in rows["js/lib.js"].static_refs)
    assert any(ref.endswith("static/js/main.mjs") for ref in rows["js/worker.js"].static_refs)


def test_static_tag_with_as_clause_is_a_template_reference(tmp_path):
    _write(tmp_path / "static" / "js" / "z.js", "")
    _write(
        tmp_path / "x" / "templates" / "x" / "page.html",
        "{% static 'js/z.js' as zurl %}<script src=\"{{ zurl }}\"></script>",
    )
    row = _by_path(collect_static(tmp_path))["js/z.js"]
    assert any(ref.endswith("x/templates/x/page.html") for ref in row.template_refs)


def test_static_reference_from_test_file_does_not_count(tmp_path):
    _write(tmp_path / "static" / "js" / "b.js", "")
    _write(tmp_path / "static" / "js" / "a.test.js", 'import "./b.js";\n')
    row = _by_path(collect_static(tmp_path))["js/b.js"]
    assert row.static_refs == ()


def test_unreferenced_static_has_empty_static_refs(tmp_path):
    _write(tmp_path / "static" / "css" / "lonely.css", "body{}")
    assert _by_path(collect_static(tmp_path))["css/lonely.css"].static_refs == ()


def test_real_tree_golos_font_is_referenced_by_input_css():
    row = _by_path(collect_static())["vendor/golos/golos-latin-wght-normal.woff2"]
    assert rel(APP / "static" / "css" / "input.css") in row.static_refs
