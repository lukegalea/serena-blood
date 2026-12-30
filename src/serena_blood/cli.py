"""serena-blood command line interface: install, doctor, start."""

import argparse
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

from solidlsp.ls_exceptions import SolidLSPException

from serena_blood import register
from serena_blood.language_server import BloodDependencyProvider, BloodLanguageServer, resolve_std_version
from serena_blood.standalone import (
    STANDALONE_VERSION,
    default_install_dir,
    default_std_dir,
    ensure_standalone,
    ensure_std,
    target,
)


def cmd_install(args: argparse.Namespace) -> int:
    hashes: dict[str, str] = {}
    for item in args.sha256 or []:
        if "=" not in item:
            print(f"error: --sha256 expects TARGET=HEX, got: {item}", file=sys.stderr)
            return 2
        key, _, value = item.partition("=")
        hashes[key.strip()] = value.strip().lower()
    selected = hashes.get(target()) if hashes else None
    path = ensure_standalone(
        version=args.version, sha256_override=selected, install_dir=Path(args.dir) if args.dir else None
    )
    print(path)
    return 0


def cmd_std_install(args: argparse.Namespace) -> int:
    version = args.version or _resolve_std_version_for_cli()
    if version is None:
        print(
            "error: cannot resolve the std version (no --version, no toolchain pin in workspace.blood/package.blood, "
            "blood not on PATH)",
            file=sys.stderr,
        )
        return 1
    std_dir = ensure_std(version, Path(args.dir) if args.dir else None)
    count = sum(1 for _ in std_dir.rglob("*.blood"))
    print(f"{std_dir} ({count} files)")
    return 0


def _resolve_std_version_for_cli() -> str | None:
    version, _source = resolve_std_version(os.getcwd(), {})
    return version


def _doctor_std_lines() -> list[str]:
    """Std source cache status lines for doctor (non-mutating: never downloads)."""
    version, source = resolve_std_version(os.getcwd(), {})
    if version is None:
        return [
            "std: unavailable (cannot resolve version: no toolchain pin in workspace.blood/package.blood and blood not on PATH)"
        ]
    std_dir = default_std_dir(version)
    if not (std_dir / ".complete").is_file():
        lines = [
            f"std: unavailable (v{version} not installed; run: serena-blood std install, or start a project to fetch it)"
        ]
    else:
        count = sum(1 for _ in std_dir.rglob("*.blood"))
        lines = [f"std: v{version} (from {source}) -> {std_dir} ({count} files)"]
    if ".cache" in std_dir.parts:
        lines.append(
            "std: warning — std path contains an ignored directory component (.cache); set ls_specific_settings.blood.std_dir"
        )
    return lines


def _resolve_launch_command(backend: str) -> list[str]:
    """Resolve the launch command for a backend without starting a server."""
    from solidlsp.settings import SolidLSPSettings

    settings = SolidLSPSettings()
    provider = BloodDependencyProvider(settings.CustomLSSettings({}), settings.ls_resources_dir, backend)
    return provider.create_launch_command()


def cmd_doctor(args: argparse.Namespace) -> int:
    register()

    from solidlsp.ls_config import LanguageServerConfig, LanguageServerRegistry
    from solidlsp.ls_exceptions import SolidLSPException
    from solidlsp.settings import SolidLSPSettings

    status = 0

    try:
        ls_id = LanguageServerRegistry.get_instance().resolve("blood")
        print(f"registry:  blood -> {ls_id.get_ls_class().__module__}.{ls_id.get_ls_class().__name__}")
    except ValueError as e:
        print(f"registry:  FAILED ({e})", file=sys.stderr)
        return 1

    standalone_bin = shutil.which("blood-language-server")
    print(f"standalone PATH binary: {standalone_bin or '-'}")
    print(
        f"standalone managed:     {default_install_dir() / f'blood-language-server-v{STANDALONE_VERSION}' / 'blood-language-server'}"
    )

    for line in _doctor_std_lines():
        print(line)

    blood = shutil.which("blood")
    if blood:
        version = subprocess.run([blood, "--version"], capture_output=True, text=True, check=False).stdout.strip()
        print(f"compiler:   {blood} ({version or 'version unknown'})")
    else:
        print("compiler:   blood not on PATH (compiler backend unavailable)")
        status = 1

    for backend in ("standalone", "compiler"):
        try:
            cmd = _resolve_launch_command(backend)
            print(f"launch [{backend}]: {' '.join(cmd)}")
        except SolidLSPException as e:
            print(f"launch [{backend}]: UNAVAILABLE ({e})", file=sys.stderr)
            status = 1

    if args.project:
        project = Path(args.project).resolve()
        if not project.is_dir():
            print(f"error: project path does not exist: {project}", file=sys.stderr)
            return 1
        started = time.perf_counter()
        config = LanguageServerConfig(
            ls_id=LanguageServerRegistry.get_instance().resolve("blood"), trace_lsp_communication=False
        )
        settings = SolidLSPSettings(
            solidlsp_dir=str(default_install_dir() / "solidlsp"),
            project_data_path=str(project / ".serena"),
            ls_specific_settings={"blood": {"backend": "standalone"}},
        )
        ls = BloodLanguageServer.create(config, str(project), timeout=300, solidlsp_settings=settings)
        with ls.start_server_context():
            elapsed = time.perf_counter() - started
            print(f"startup:   {elapsed:.2f} s for initialize + first documentSymbol on {project}")
    return status


def cmd_start(args: argparse.Namespace) -> int:
    serena = shutil.which("serena")
    if serena is None:
        print("error: serena not found on PATH (install with: uv tool install -p 3.13 serena-agent)", file=sys.stderr)
        return 1
    argv = [serena, "start-mcp-server", "--project", args.project]
    if args.context:
        argv += ["--context", args.context]
    if args.mode:
        argv += ["--transport", args.mode]
    os.execv(serena, argv)


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(prog="serena-blood", description="Blood language-server adapter for Serena")
    sub = parser.add_subparsers(dest="command", required=True)

    p_install = sub.add_parser("install", help="download the standalone blood-language-server")
    p_install.add_argument("--version", default=STANDALONE_VERSION)
    p_install.add_argument(
        "--sha256", action="append", metavar="TARGET=HEX", help="pin the archive hash for a target triple"
    )
    p_install.add_argument("--dir", help="install directory (default: $SERENA_BLOOD_HOME or user cache)")
    p_install.set_defaults(func=cmd_install)

    p_std = sub.add_parser("std", help="manage the Blood std source cache")
    p_std_sub = p_std.add_subparsers(dest="std_command", required=True)
    p_std_install = p_std_sub.add_parser(
        "install", help="download the Blood std sources (std/**.blood, tests excluded)"
    )
    p_std_install.add_argument(
        "--version", default=None, help="std version (default: toolchain pin or installed compiler)"
    )
    p_std_install.add_argument("--dir", help="parent cache directory (default: $SERENA_BLOOD_HOME or ~/.serena-blood)")
    p_std_install.set_defaults(func=cmd_std_install)

    p_doctor = sub.add_parser("doctor", help="print resolved binaries, launch commands, and registry status")
    p_doctor.add_argument("--project", help="also start the language server on this project and time it")
    p_doctor.set_defaults(func=cmd_doctor)

    p_start = sub.add_parser("start", help="launch the Serena MCP server (exec serena start-mcp-server)")
    p_start.add_argument("--project", required=True)
    p_start.add_argument("--context", default=None)
    p_start.add_argument("--mode", default=None, help="transport mode, e.g. stdio")
    p_start.set_defaults(func=cmd_start)

    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (SolidLSPException, ValueError, OSError, subprocess.SubprocessError) as e:
        print(f"error: {e}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    sys.exit(main())
