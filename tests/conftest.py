"""Shared fixtures for serena-blood tests."""

import shutil
from pathlib import Path

import pytest

import serena_blood  # noqa: F401  — importing registers the Blood language server
from serena_blood import register

register()

FIXTURE_REPO = Path(__file__).parent / "resources" / "repos" / "blood" / "test_repo"


def create_ls(repo_path: Path, backend: str, tmp_root: Path):
    """Create (but do not start) a Blood language server for the given repository copy."""
    from solidlsp import SolidLanguageServer
    from solidlsp.ls_config import LanguageServerConfig, LanguageServerRegistry
    from solidlsp.settings import SolidLSPSettings

    config = LanguageServerConfig(
        ls_id=LanguageServerRegistry.get_instance().resolve("blood"), trace_lsp_communication=False
    )
    settings = SolidLSPSettings(
        solidlsp_dir=str(tmp_root / "solidlsp"),
        project_data_path=str(repo_path / ".serena"),
        ls_specific_settings={"blood": {"backend": backend}},
    )
    return SolidLanguageServer.create(config, str(repo_path), timeout=300, solidlsp_settings=settings)


def copy_fixture(tmp_path_factory, name: str) -> Path:
    dest = tmp_path_factory.mktemp(name) / "test_repo"
    shutil.copytree(FIXTURE_REPO, dest)
    return dest


@pytest.fixture(scope="class")
def ls(request, tmp_path_factory):
    """Blood language server parametrized over both backends, running on a fresh fixture copy."""
    backend = request.param
    if backend == "compiler" and shutil.which("blood") is None:
        pytest.skip("blood toolchain not on PATH")
    if backend == "compiler":
        request.node.add_marker(pytest.mark.compiler_backend)
    repo = copy_fixture(tmp_path_factory, f"blood-{backend}")
    server = create_ls(repo, backend, tmp_path_factory.mktemp(f"solidlsp-{backend}"))
    with server.start_server_context():
        yield server


@pytest.fixture(scope="module")
def ls_compiler(tmp_path_factory):
    """Compiler-backend Blood language server for the references error contract."""
    if shutil.which("blood") is None:
        pytest.skip("blood toolchain not on PATH")
    repo = copy_fixture(tmp_path_factory, "blood-compiler-contract")
    server = create_ls(repo, "compiler", tmp_path_factory.mktemp("solidlsp-compiler-contract"))
    with server.start_server_context():
        yield server
