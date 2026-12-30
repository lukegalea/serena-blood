"""Exact-assertion tests for the Blood SolidLSP adapter, over both backends."""

import json
import logging
import os
import shutil
from contextlib import contextmanager
from pathlib import Path

import pytest
from conftest import copy_fixture, create_ls
from solidlsp.ls_exceptions import SolidLSPException

from serena_blood.language_server import resolve_std_version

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
def project_code_editor(repo_path: Path, ls_specific_settings: dict | None = None):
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
        ls_specific_settings={"blood": {"backend": "standalone", **(ls_specific_settings or {})}},
    )
    project = Project(project_root=str(repo_path), project_config=project_config, serena_config=serena_config)
    project.create_language_server_manager()
    try:
        yield repo_path, LanguageServerCodeEditor(LanguageServerSymbolRetriever(project))
    finally:
        project.shutdown(timeout=5)


@contextmanager
def project_agent(repo_path: Path, ls_specific_settings: dict | None = None):
    """Yield (repo, SerenaAgent) with the project activated and background init tasks drained.

    The agent owns the language server manager; shut the project down to stop its servers.
    """
    import time

    from serena.agent import SerenaAgent
    from serena.config.serena_config import ProjectConfig, RegisteredProject, SerenaConfig
    from serena.project import Project
    from solidlsp.ls_config import LanguageServerRegistry

    serena_config = SerenaConfig(log_level=logging.INFO, web_dashboard=False)
    project_config = ProjectConfig(
        project_name="blood_agent_test",
        language_servers=[LanguageServerRegistry.get_instance().resolve("blood")],
        ignored_paths=[],
        read_only=False,
        ignore_all_files_in_gitignore=True,
        initial_prompt="",
        encoding="utf-8",
        ls_specific_settings={"blood": {"backend": "standalone", **(ls_specific_settings or {})}},
    )
    project = Project(project_root=str(repo_path), project_config=project_config, serena_config=serena_config)
    serena_config.add_registered_project(
        RegisteredProject(project_root=str(repo_path), project_config=project_config, project_instance=project)
    )
    agent = SerenaAgent(project=str(repo_path), serena_config=serena_config)
    try:
        deadline = time.monotonic() + 120
        while agent.get_current_tasks() and time.monotonic() < deadline:
            time.sleep(0.2)
        yield repo_path, agent
    finally:
        project.shutdown(timeout=10)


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
class TestCompilerReferences:
    def test_references_on_compiler_backend_are_exact(self, ls_compiler_refs) -> None:
        repo = Path(ls_compiler_refs.repository_root_path)
        def_line, def_col = _line_col(repo, MAIN, "pub fn greet(", "greet")
        references = ls_compiler_refs.request_references(MAIN, def_line, def_col)
        # the compiler records direct-call edges and reports each caller's enclosing binding line:
        # greet is called inside `pub fn main` (line 7) and `test "greets"` (line 11), both 1-based
        main_fn_line, _ = _line_col(repo, MAIN, "pub fn main(", "main")
        greets_line, _ = _line_col(repo, MAIN, 'test "greets"', "greets")
        actual = sorted((r["range"]["start"]["line"], r["range"]["start"]["character"]) for r in references)
        expected = sorted([(main_fn_line, 0), (greets_line, 0)])
        assert actual == expected, f"expected the two caller bindings, got {actual}"
        assert all(r["uri"].endswith(MAIN) for r in references)

    def test_references_type_symbol_on_compiler_backend(self, ls_compiler_refs) -> None:
        repo = Path(ls_compiler_refs.repository_root_path)
        def_line, def_col = _line_col(repo, HELPER, "pub struct Caps", "Caps")
        render_line, _ = _line_col(repo, HELPER, "pub fn Caps.render(c: Caps)", "Caps")
        references = ls_compiler_refs.request_references(HELPER, def_line, def_col)
        assert len(references) == 1, f"expected exactly the render signature, got {references}"
        loc = references[0]
        assert loc["uri"].endswith(HELPER)
        assert loc["range"]["start"]["line"] == render_line
        line_text = (repo / HELPER).read_text().splitlines()[render_line]
        col = loc["range"]["start"]["character"]
        assert line_text[col : col + len("Caps")] == "Caps", f"column does not land on Caps: {line_text!r} @{col}"

    def test_references_provider_index_on_compiler_raises(self, tmp_path_factory) -> None:
        if shutil.which("blood") is None:
            pytest.skip("blood toolchain not on PATH")
        repo = copy_fixture(tmp_path_factory, "blood-provider-index")
        server = create_ls(
            repo, "compiler", tmp_path_factory.mktemp("solidlsp-provider-index"), references_provider="index"
        )
        with server.start_server_context():
            def_line, def_col = _line_col(repo, MAIN, "pub fn greet(", "greet")
            with pytest.raises(SolidLSPException, match="references_provider"):
                server.request_references(MAIN, def_line, def_col)


@pytest.mark.blood
class TestStdIndexing:
    def test_std_sources_indexed(self, ls_std) -> None:
        from solidlsp.ls_utils import SymbolUtils

        repo = Path(ls_std.repository_root_path)
        symbols = ls_std.request_full_symbol_tree()
        assert SymbolUtils.symbol_tree_contains_name(symbols, "write_out"), "write_out not found in std symbol tree"
        call_line, call_col = _line_col(repo, MAIN, "std.sys.Stdio.write_out(", "write_out")
        locations = ls_std.request_definition(MAIN, call_line, call_col)
        assert len(locations) == 1, f"expected one definition for write_out, got {locations}"
        loc = locations[0]
        expected_path = str(Path(ls_std._std_root) / "sys" / "host.blood")
        assert loc["absolutePath"] == expected_path, f"unexpected definition: {loc}"
        assert loc["range"]["start"]["line"] == 173  # pinned: fn write_out in v0.0.26 std/sys/host.blood

    def test_find_symbol_std_docs(self, ls_std, std_cache) -> None:
        with project_agent(Path(ls_std.repository_root_path), {"std_dir": str(std_cache.parent)}) as (_repo, agent):
            from serena.tools.symbol_tools import FindSymbolTool

            out = agent.get_tool(FindSymbolTool).apply("write_out", include_info=True)
        entries = json.loads(out)
        host = [e for e in entries if str(e.get("relative_path", "")).endswith("std-v0.0.26/std/sys/host.blood")]
        rels = [e.get("relative_path") for e in entries]
        assert host, f"no std/std/sys/host.blood entry in find_symbol results: {rels}"
        assert "Writes all of" in json.dumps(host[0].get("info")), (
            f"compiler docs missing from info: {host[0].get('info')}"
        )

    def test_std_not_ignored(self, ls_std) -> None:
        assert ls_std._std_root is not None
        std_file = next(Path(ls_std._std_root).rglob("*.blood"))
        rel = os.path.relpath(std_file, ls_std.repository_root_path)
        assert ls_std.is_ignored_path(rel) is False, f"std file wrongly ignored: {rel}"
        assert ls_std.is_ignored_path(".cache/x.blood") is True

    def test_std_version_resolution(self, tmp_path) -> None:
        (tmp_path / "workspace.blood").write_text('toolchain: "0.0.23"')
        assert resolve_std_version(str(tmp_path), {}) == ("0.0.23", "workspace.blood")
        assert resolve_std_version(str(tmp_path), {"std_version": "0.0.26"}) == ("0.0.26", "setting")

    def test_std_failure_is_non_fatal(self, tmp_path_factory, monkeypatch) -> None:
        from serena_blood import language_server as ls_module

        def _boom(version, install_dir=None):
            raise SolidLSPException("boom")

        monkeypatch.setattr(ls_module, "ensure_std", _boom)
        repo = copy_fixture(tmp_path_factory, "blood-std-fail")
        server = create_ls(repo, "standalone", tmp_path_factory.mktemp("solidlsp-std-fail"))
        with server.start_server_context():
            assert server._std_root is None
            syms, _ = server.request_document_symbols(MAIN).get_all_symbols_and_roots()
            assert {s["name"] for s in syms} == {"greet", "main"}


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
