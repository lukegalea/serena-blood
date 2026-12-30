"""Shared fixtures for serena-blood tests."""

import shutil
from pathlib import Path

import pytest

import serena_blood  # noqa: F401  — importing registers the Blood language server
from serena_blood import register

register()

FIXTURE_REPO = Path(__file__).parent / "resources" / "repos" / "blood" / "test_repo"


def create_ls(repo_path: Path, backend: str, tmp_root: Path, **settings):
    """Create (but do not start) a Blood language server for the given repository copy.

    Extra keyword arguments are merged into ``ls_specific_settings.blood``.
    """
    from solidlsp import SolidLanguageServer
    from solidlsp.ls_config import LanguageServerConfig, LanguageServerRegistry
    from solidlsp.settings import SolidLSPSettings

    config = LanguageServerConfig(
        ls_id=LanguageServerRegistry.get_instance().resolve("blood"), trace_lsp_communication=False
    )
    settings_obj = SolidLSPSettings(
        solidlsp_dir=str(tmp_root / "solidlsp"),
        project_data_path=str(repo_path / ".serena"),
        ls_specific_settings={"blood": {"backend": backend, **settings}},
    )
    return SolidLanguageServer.create(config, str(repo_path), timeout=300, solidlsp_settings=settings_obj)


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
def ls_compiler_refs(tmp_path_factory):
    """Compiler-backend Blood language server for the references contract."""
    if shutil.which("blood") is None:
        pytest.skip("blood toolchain not on PATH")
    repo = copy_fixture(tmp_path_factory, "blood-compiler-refs")
    server = create_ls(repo, "compiler", tmp_path_factory.mktemp("solidlsp-compiler-refs"))
    with server.start_server_context():
        yield server


@pytest.fixture(scope="session")
def std_cache(tmp_path_factory):
    """Blood std sources for v0.0.26, downloaded once per session into the session tmp."""
    from serena_blood.standalone import ensure_std

    return ensure_std("0.0.26", tmp_path_factory.mktemp("std-cache"))


@pytest.fixture(scope="module")
def ls_std(tmp_path_factory, std_cache):
    """Standalone Blood language server indexing the session std cache."""
    repo = copy_fixture(tmp_path_factory, "blood-std")
    server = create_ls(repo, "standalone", tmp_path_factory.mktemp("solidlsp-std"), std_dir=str(std_cache.parent))
    with server.start_server_context():
        yield server
