"""Exact-assertion tests for the Blood SolidLSP adapter, over both backends."""

import logging
from contextlib import contextmanager
from pathlib import Path

import pytest
from conftest import copy_fixture, create_ls
from solidlsp.ls_exceptions import SolidLSPException

MAIN = "main.blood"
HELPER = str(Path("lib") / "helper.blood")


def _line_col(repo: Path, rel_path: str, needle: str, ident: str | None = None) -> tuple[int, int]:
    """0-indexed (line, col) of the first occurrence of ``needle``; col of ``ident`` within it."""
    text = (repo / rel_path).read_text()
    lines = text.splitlines()
    for i, line in enumerate(lines):
        col = line.find(needle)
        if col >= 0:
            if ident is not None:
                col += line[col:].index(ident)
            return i, col
    raise AssertionError(f"{needle!r} not found in {rel_path}")


@contextmanager
def project_code_editor(repo_path: Path):
    """Yield (repo, LanguageServerCodeEditor) backed by a Serena Project on the given copy."""
    from serena.code_editor import LanguageServerCodeEditor
    from serena.config.serena_config import ProjectConfig, SerenaConfig
    from serena.project import Project
    from serena.symbol import LanguageServerSymbolRetriever
    from solidlsp.ls_config import LanguageServerRegistry

    serena_config = SerenaConfig(log_level=logging.INFO, web_dashboard=False)
    project_config = ProjectConfig(
        project_name="blood_edit_test",
        language_servers=[LanguageServerRegistry.get_instance().resolve("blood")],
        ignored_paths=[],
        read_only=False,
        ignore_all_files_in_gitignore=True,
        initial_prompt="",
        encoding="utf-8",
        ls_specific_settings={"blood": {"backend": "standalone"}},
    )
    project = Project(project_root=str(repo_path), project_config=project_config, serena_config=serena_config)
    project.create_language_server_manager()
    try:
        yield repo_path, LanguageServerCodeEditor(LanguageServerSymbolRetriever(project))
    finally:
        project.shutdown(timeout=5)


@pytest.mark.blood
@pytest.mark.parametrize("ls", ["standalone", "compiler"], indirect=True)
class TestBloodBasics:
    def test_ls_is_running(self, ls) -> None:
        assert ls.is_running()

    def test_document_symbols_main(self, ls) -> None:
        all_symbols, _ = ls.request_document_symbols(MAIN).get_all_symbols_and_roots()
        by_kind = {(s["name"], s["kind"]) for s in all_symbols}
        expected = {("greet", 12), ("main", 12)}
        if ls.backend == "compiler":
            # the compiler backend reports `test` blocks as functions named after the title
            expected = expected | {("greets", 12)}
        assert by_kind == expected, f"unexpected document symbols: {sorted(by_kind)}"

    def test_document_symbols_helper(self, ls) -> None:
        all_symbols, _ = ls.request_document_symbols(HELPER).get_all_symbols_and_roots()
        by_kind = {(s["name"], s["kind"]) for s in all_symbols}
        if ls.backend == "standalone":
            expected = {("shout", 12), ("Caps", 23), ("text", 8), ("width", 8), ("render", 6)}
        else:
            # the compiler backend flattens methods to `Caps.render` and reports test blocks
            expected = {("shout", 12), ("Caps", 23), ("Caps.render", 12), ("shouts a", 12)}
        assert by_kind == expected, f"unexpected document symbols: {sorted(by_kind)}"

    def test_find_symbol(self, ls) -> None:
        from solidlsp.ls_utils import SymbolUtils

        symbols = ls.request_full_symbol_tree()
        assert SymbolUtils.symbol_tree_contains_name(symbols, "greet"), "greet not found in symbol tree"
        assert SymbolUtils.symbol_tree_contains_name(symbols, "shout"), "shout not found in symbol tree"

    def test_find_symbol_body(self, ls) -> None:
        repo = Path(ls.repository_root_path)
        line, col = _line_col(repo, MAIN, "pub fn greet(", "greet")
        symbol = ls.request_containing_symbol(MAIN, line, col, include_body=True)
        assert symbol is not None and symbol["name"] == "greet"
        body = symbol["body"]
        body_text = body.get_text() if hasattr(body, "get_text") else str(body)
        assert '"hello, $name\\n"' in body_text, f"body mismatch: {body_text!r}"

    def test_find_definition_within_file(self, ls) -> None:
        repo = Path(ls.repository_root_path)
        def_line, def_col = _line_col(repo, MAIN, "pub fn greet(", "greet")
        call_line, call_col = _line_col(repo, MAIN, 'greet("blood")', "greet")
        locations = ls.request_definition(MAIN, call_line, call_col)
        assert locations, "no definition returned for greet call"
        loc = locations[0]
        assert loc["uri"].endswith(MAIN)
        assert loc["range"]["start"]["line"] == def_line
        assert loc["range"]["start"]["character"] == def_col

    def test_find_definition_across_files(self, ls) -> None:
        repo = Path(ls.repository_root_path)
        def_line, def_col = _line_col(repo, HELPER, "pub fn shout(", "shout")
        call_line, call_col = _line_col(repo, MAIN, "helper.shout(", "shout")
        locations = ls.request_definition(MAIN, call_line, call_col)
        assert locations, "no definition returned for helper.shout call"
        loc = locations[0]
        assert loc["uri"].endswith(HELPER), f"definition not in helper.blood: {loc['uri']}"
        assert loc["range"]["start"]["line"] == def_line
        assert loc["range"]["start"]["character"] == def_col


@pytest.mark.blood
@pytest.mark.parametrize("ls", ["standalone"], indirect=True)
class TestBloodReferences:
    def test_find_references_within_file(self, ls) -> None:
        repo = Path(ls.repository_root_path)
        def_line, def_col = _line_col(repo, MAIN, "pub fn greet(", "greet")
        call_main = _line_col(repo, MAIN, 'greet("world")', "greet")
        call_test = _line_col(repo, MAIN, 'greet("blood")', "greet")
        references = ls.request_references(MAIN, def_line, def_col)
        actual = sorted((r["range"]["start"]["line"], r["range"]["start"]["character"]) for r in references)
        assert actual == sorted([call_main, call_test]), f"expected exactly the two call sites, got {actual}"

    def test_find_references_across_files(self, ls) -> None:
        repo = Path(ls.repository_root_path)
        def_line, def_col = _line_col(repo, HELPER, "pub fn shout(", "shout")
        call_main = _line_col(repo, MAIN, "helper.shout(", "shout")
        call_helper_test = _line_col(repo, HELPER, 'shout("a")', "shout")
        references = ls.request_references(HELPER, def_line, def_col)
        actual = sorted((r["range"]["start"]["line"], r["range"]["start"]["character"]) for r in references)
        assert actual == sorted([call_main, call_helper_test]), f"expected both call sites, got {actual}"


@pytest.mark.blood
class TestCompilerReferencesContract:
    def test_references_raise_clear_error(self, ls_compiler) -> None:
        repo = Path(ls_compiler.repository_root_path)
        def_line, def_col = _line_col(repo, MAIN, "pub fn greet(", "greet")
        with pytest.raises(SolidLSPException, match="no find-references"):
            ls_compiler.request_references(MAIN, def_line, def_col)


@pytest.mark.blood
class TestBloodEdits:
    @pytest.fixture()
    def edit_ctx(self, tmp_path_factory):
        repo = copy_fixture(tmp_path_factory, "blood-edit")
        server = create_ls(repo, "standalone", tmp_path_factory.mktemp("solidlsp-edit"))
        with server.start_server_context(), project_code_editor(repo) as (repo, editor):
            yield repo, editor

    def _read(self, repo: Path, rel_path: str) -> str:
        return (repo / rel_path).read_text()

    def test_replace_symbol_body(self, edit_ctx) -> None:
        repo, editor = edit_ctx
        editor.replace_body(
            "greet",
            MAIN,
            'pub fn greet(name: str) -> str {\n    "hi, $name\\n"\n}',
        )
        expected = (
            "namespace test_repo\n"
            "\n"
            'pub fn greet(name: str) -> str {\n    "hi, $name\\n"\n}\n'
            "\n"
            "pub fn main() needs { std.sys.Stdio } fails { std.sys.IoError } {\n"
            '    std.sys.Stdio.write_out(helper.shout(greet("world")))?\n'
            "}\n"
            "\n"
            'test "greets" {\n'
            '    assert greet("blood") == "hello, blood\\n"\n'
            "}\n"
        )
        assert self._read(repo, MAIN) == expected

    def test_insert_after_symbol(self, edit_ctx) -> None:
        repo, editor = edit_ctx
        editor.insert_after_symbol(
            "greet",
            MAIN,
            'pub fn loud_greet(name: str) -> str {\n    "HELLO, $name\\n"\n}\n',
        )
        expected = (
            "namespace test_repo\n"
            "\n"
            'pub fn greet(name: str) -> str {\n    "hello, $name\\n"\n}\n'
            "\n"
            'pub fn loud_greet(name: str) -> str {\n    "HELLO, $name\\n"\n}\n'
            "\n"
            "pub fn main() needs { std.sys.Stdio } fails { std.sys.IoError } {\n"
            '    std.sys.Stdio.write_out(helper.shout(greet("world")))?\n'
            "}\n"
            "\n"
            'test "greets" {\n'
            '    assert greet("blood") == "hello, blood\\n"\n'
            "}\n"
        )
        assert self._read(repo, MAIN) == expected

    def test_insert_before_symbol(self, edit_ctx) -> None:
        repo, editor = edit_ctx
        editor.insert_before_symbol(
            "main",
            MAIN,
            'pub fn quiet() -> str {\n    "shh\\n"\n}\n',
        )
        expected = (
            "namespace test_repo\n"
            "\n"
            'pub fn greet(name: str) -> str {\n    "hello, $name\\n"\n}\n'
            "\n"
            'pub fn quiet() -> str {\n    "shh\\n"\n}\n'
            "\n"
            "pub fn main() needs { std.sys.Stdio } fails { std.sys.IoError } {\n"
            '    std.sys.Stdio.write_out(helper.shout(greet("world")))?\n'
            "}\n"
            "\n"
            'test "greets" {\n'
            '    assert greet("blood") == "hello, blood\\n"\n'
            "}\n"
        )
        assert self._read(repo, MAIN) == expected
