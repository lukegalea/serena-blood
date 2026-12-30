"""Blood language server implementation for SolidLSP.

Two backends:

* ``standalone`` (default): the Rust ``blood-language-server`` shipped with
  LegacyCodeHQ/vscode-blood. Full LSP surface including workspace-wide references.
* ``compiler``: the compiler's built-in ``blood lsp``. Diagnostics, hover,
  definition, documentSymbol, foldingRange, workspace/symbol — but *no*
  references, completion, or rename.
"""

import json
import logging
import os
import re
import shutil
import subprocess
from pathlib import Path

from solidlsp.dependency_provider import LanguageServerDependencyProviderBaseCommand
from solidlsp.ls import SolidLanguageServer, SymbolBody
from solidlsp.ls_config import LanguageServerConfig
from solidlsp.ls_exceptions import SolidLSPException
from solidlsp.settings import SolidLSPSettings

from serena_blood.standalone import STANDALONE_VERSION, default_install_dir, ensure_standalone, ensure_std

log = logging.getLogger(__name__)

_BACKENDS = ("standalone", "compiler")

_WARM_UP_SKIP_DIRS = {"target", ".blood", ".cache", "node_modules", ".git"}


def _code_spans(line: str) -> str:
    """Blank out string-literal contents and ``//`` comments so brace matching sees only code."""
    out: list[str] = []
    in_str = False
    i = 0
    while i < len(line):
        ch = line[i]
        if in_str:
            if ch == "\\" and i + 1 < len(line):
                out.append("  ")
                i += 2
                continue
            if ch == '"':
                in_str = False
            out.append(" ")
        elif ch == '"':
            in_str = True
            out.append(" ")
        elif ch == "/" and line[i + 1 : i + 2] == "/":
            out.append(" " * (len(line) - i))
            break
        else:
            out.append(ch)
        i += 1
    return "".join(out)


def _extend_symbol_range(symbol: dict, lines: list[str]) -> None:
    """Extend a name-only symbol range to the full source span of its definition.

    The standalone server reports SymbolInformation with ranges covering just the
    identifier; Serena's symbol editing needs statement-level ranges. Computes the
    span by brace matching from the declaration opener line. Symbols that already
    carry a full range (the compiler backend) are left untouched.
    """
    for child in symbol.get("children", []) or []:
        _extend_symbol_range(child, lines)
    location = symbol.get("location")
    if not location:
        return
    rng = location.get("range")
    sel = symbol.get("selectionRange") or rng
    if not rng or not sel or rng != sel:
        return
    start_line, _start_col = sel["start"]["line"], sel["start"]["character"]
    opener = start_line
    # multi-line parameter lists: signature opener lines above end with `,` or `(`
    while opener > 0 and lines[opener - 1].rstrip().endswith((",", "(")):
        opener -= 1
    opener_code = _code_spans(lines[opener])
    stmt_col = len(opener_code) - len(opener_code.lstrip())
    bal = 0
    last_open: tuple[int, int] | None = None
    end: dict | None = None
    for i in range(opener, len(lines)):
        text = _code_spans(lines[i])
        for j, ch in enumerate(text):
            if ch == "{":
                if bal == 0:
                    last_open = (i, j)
                bal += 1
            elif ch == "}":
                bal -= 1
                if bal == 0 and last_open is not None:
                    end = {"line": i, "character": j + 1}
                    break
        if end:
            break
    if last_open is None or end is None:
        return
    new_range = {"start": {"line": opener, "character": stmt_col}, "end": end}
    location["range"] = new_range
    if "range" in symbol:
        symbol["range"] = new_range
    if symbol.get("body") is not None:
        symbol["body"] = SymbolBody(lines, opener, stmt_col, end["line"], end["character"])


_REFERENCES_PROVIDERS = ("auto", "index", "compiler")

_TOOLCHAIN_RE = re.compile(r'toolchain\s*:\s*"([^"]+)"')


def resolve_std_version(repository_root_path: str, settings: dict) -> tuple[str | None, str]:
    """Resolve which Blood std version to index: the explicit setting, then the workspace
    toolchain pin (``workspace.blood`` before ``package.blood`` at the repo root), then the
    installed compiler. Returns ``(version, source)``; version is ``None`` when unresolved.
    """
    pinned = settings.get("std_version")
    if pinned:
        return str(pinned), "setting"
    root = Path(repository_root_path)
    for name in ("workspace.blood", "package.blood"):
        try:
            text = (root / name).read_text(encoding="utf-8")
        except OSError:
            continue
        match = _TOOLCHAIN_RE.search(text)
        if match:
            return match.group(1), name
    blood = settings.get("compiler_path") or shutil.which("blood")
    if blood:
        try:
            proc = subprocess.run(
                [blood, "--version", "--json"], capture_output=True, text=True, timeout=30, check=False
            )
            version = json.loads(proc.stdout).get("version")
            if version:
                return str(version), "blood --version"
        except (OSError, subprocess.SubprocessError, ValueError):
            pass
    return None, "unresolved"


def _hover_code(hover: dict | None) -> str:
    """First line of the first fenced code block in a hover, or the whole text."""
    if not hover:
        return ""
    contents = hover.get("contents")
    if isinstance(contents, dict):
        text = str(contents.get("value", ""))
    elif isinstance(contents, list):
        text = "\n".join(str(item.get("value", "")) if isinstance(item, dict) else str(item) for item in contents)
    else:
        text = str(contents or "")
    fenced = re.search(r"```[^\n]*\n([^\n]*)", text)
    return fenced.group(1).strip() if fenced else text.strip()


def _qualified_binding(code: str) -> str:
    """Qualified binding name from a compiler hover line: ``test <name>`` or the first dotted
    identifier (``pub fn test_repo.helper.shout(...)`` -> ``test_repo.helper.shout``)."""
    if code.startswith("test "):
        return code[5:].strip()
    dotted = re.findall(r"[A-Za-z_]\w*(?:\.[A-Za-z_]\w*)+", code)
    if not dotted:
        raise SolidLSPException(f"cannot determine the qualified symbol name from hover: {code!r}")
    return dotted[0]


class BloodDependencyProvider(LanguageServerDependencyProviderBaseCommand):
    """Builds the launch command for a backend, honouring the standard user overrides."""

    def __init__(self, custom_settings, ls_resources_dir: str, backend: str) -> None:
        super().__init__(custom_settings, ls_resources_dir)
        self.backend = backend

    def _create_default_base_command(self) -> list[str]:
        if self.backend == "standalone":
            found = shutil.which("blood-language-server")
            if found:
                return [found]
            binary = ensure_standalone(
                version=self._custom_settings.get("standalone_version", STANDALONE_VERSION),
                sha256_override=self._custom_settings.get("standalone_sha256"),
                install_dir=default_install_dir(),
            )
            return [str(binary)]
        blood = shutil.which("blood")
        if blood is None:
            raise SolidLSPException(
                "Blood compiler not found on PATH. Install it with: "
                "curl -fsSL https://blood-lang.org/install.sh | sh "
                "(or point ls_specific_settings.blood.ls_path / ls_base_cmd at the blood binary)"
            )
        return [blood, "lsp"]

    def _create_launch_command_from_base_command(self, base_command: list[str]) -> list[str]:
        return base_command

    def create_launch_command_env(self) -> dict[str, str]:
        compiler_path = self._custom_settings.get("compiler_path")
        if compiler_path is None:
            return {}
        # Mirrors the standalone server's BLOOD_COMPILER env (empty string disables
        # its compiler integration entirely).
        return {"BLOOD_COMPILER": str(compiler_path)}


class BloodLanguageServer(SolidLanguageServer):
    """SolidLSP adapter for Blood, backed by the standalone server or the compiler's ``blood lsp``."""

    def __init__(
        self, config: LanguageServerConfig, repository_root_path: str, solidlsp_settings: SolidLSPSettings
    ) -> None:
        # Resolve and validate the backend before super().__init__(): the base class
        # creates the dependency provider (which needs the backend) and computes the
        # indexed workspace folders from `config.workspace_folders` while running.
        raw_settings = solidlsp_settings.ls_specific_settings.get("blood", {})
        backend = raw_settings.get("backend", "standalone")
        if backend not in _BACKENDS:
            raise SolidLSPException(
                f"ls_specific_settings.blood.backend must be one of {list(_BACKENDS)}, got: {backend!r}"
            )
        references_provider = raw_settings.get("references_provider", "auto")
        if references_provider not in _REFERENCES_PROVIDERS:
            raise SolidLSPException(
                f"ls_specific_settings.blood.references_provider must be one of {list(_REFERENCES_PROVIDERS)}, "
                f"got: {references_provider!r}"
            )
        self.backend = backend
        self._std_root: Path | None = None
        if raw_settings.get("std", True) and backend == "standalone":
            self._wire_std_sources(config, repository_root_path, raw_settings)
        super().__init__(config, repository_root_path, None, "blood", solidlsp_settings)
        self._capabilities: dict = {}

    def _wire_std_sources(self, config: LanguageServerConfig, repository_root_path: str, settings: dict) -> None:
        """Index the Blood std sources as an extra workspace folder (standalone backend only).

        Any failure is non-fatal: log a warning and continue without std indexing.
        """
        try:
            version, _source = resolve_std_version(repository_root_path, settings)
            if version is None:
                raise SolidLSPException(
                    "cannot resolve the std version (no toolchain pin in workspace.blood/package.blood "
                    "and blood not on PATH); set ls_specific_settings.blood.std_version"
                )
            std_dir = ensure_std(version, Path(settings["std_dir"]) if settings.get("std_dir") else None)
            self._std_root = std_dir / "std"
            if str(self._std_root) not in config.workspace_folders:
                # LanguageServerConfig is frozen but its list is mutable; appending in place
                # before super().__init__() makes the base class index the std folder too.
                config.workspace_folders.append(str(self._std_root))
        except Exception as e:  # noqa: BLE001 — std indexing must never block server startup
            log.warning("Blood std sources unavailable (%s); continuing without std indexing", e)
            self._std_root = None

    def _create_dependency_provider(self):
        return BloodDependencyProvider(self._custom_settings, self._ls_resources_dir, self.backend)

    def _create_base_initialize_params(self) -> dict:
        # `initializationOptions` from ls_specific_settings.blood is merged into the
        # InitializeParams by Serena's DefaultInitializeParamsBuilder.
        return {
            "capabilities": {
                "textDocument": {
                    "synchronization": {"didSave": True},
                    "documentSymbol": {"hierarchicalDocumentSymbolSupport": True},
                    "references": {},
                    "definition": {},
                    "hover": {},
                    "foldingRange": {},
                },
                "workspace": {"symbol": {}, "workspaceFolders": True},
            },
        }

    def _document_symbols_cache_fingerprint(self):
        # bump when _build_document_symbols_from_raw_symbols changes its output
        return 2

    def _build_document_symbols_from_raw_symbols(self, relative_file_path: str, file_buffer):
        document_symbols = super()._build_document_symbols_from_raw_symbols(relative_file_path, file_buffer)
        lines = file_buffer.split_lines()
        for root in document_symbols.root_symbols:
            _extend_symbol_range(root, lines)
        return document_symbols

    def _warm_up(self) -> None:
        """Request document symbols for one Blood file to prove liveness / finish lazy indexing."""
        root = Path(self.repository_root_path)
        for path in sorted(root.rglob("*.blood")):
            if set(path.parts) & _WARM_UP_SKIP_DIRS:
                continue
            rel = str(path.relative_to(root))
            try:
                self.request_document_symbols(rel)
            except SolidLSPException as e:
                log.warning("Blood warm-up request on %s failed: %s", rel, e)
            return

    def _start_server(self) -> None:
        def register_capability_handler(params: dict) -> None:
            return

        def window_log_message(msg: dict) -> None:
            log.info(f"LSP: window/logMessage: {msg}")

        def do_nothing(params: dict) -> None:
            return

        self.server.on_request("client/registerCapability", register_capability_handler)
        self.server.on_notification("window/logMessage", window_log_message)
        self.server.on_notification("$/progress", do_nothing)
        self.server.on_notification("textDocument/publishDiagnostics", do_nothing)

        log.info("Starting Blood language server process (%s backend)", self.backend)
        self.server.start()
        init_response = self.server.send.initialize(self._create_initialize_params())
        self._capabilities = init_response.get("capabilities", {})
        if "documentSymbolProvider" not in self._capabilities:
            raise SolidLSPException(f"blood ({self.backend}) server did not advertise documentSymbolProvider")
        self.server.notify.initialized({})
        self._warm_up()

    def _send_references_request(self, relative_file_path: str, line: int, column: int) -> list | None:
        provider = self._custom_settings.get("references_provider", "auto")
        if provider == "compiler" or (provider == "auto" and self.backend == "compiler"):
            return self._compiler_references(relative_file_path, line, column)
        if "referencesProvider" not in self._capabilities:
            raise SolidLSPException(
                "blood: the compiler 'blood lsp' backend has no find-references. "
                "Set ls_specific_settings.blood.references_provider: compiler (or use the standalone backend)."
            )
        return super()._send_references_request(relative_file_path, line, column)

    def _compiler_references(self, relative_file_path: str, line: int, column: int) -> list[dict]:
        """References via the compiler: ``blood show --callers --kind all --json <binding>``.

        Covers the direct call/type edges the compiler records; the returned Location for each
        caller points at the recorded line with the first occurrence of the short name.
        """
        blood = self._custom_settings.get("compiler_path") or shutil.which("blood")
        if not blood:
            raise SolidLSPException(
                "Blood compiler not found on PATH; references_provider=compiler needs it. "
                "Install it with: curl -fsSL https://blood-lang.org/install.sh | sh"
            )
        binding = _qualified_binding(_hover_code(self.request_hover(relative_file_path, line, column)))
        proc = subprocess.run(
            [blood, "show", "--callers", "--kind", "all", "--json", binding],
            cwd=self.repository_root_path,
            capture_output=True,
            text=True,
            timeout=60,
            check=False,
        )
        try:
            payload = json.loads(proc.stdout)
        except ValueError:
            payload = None
        if proc.returncode != 0 or not isinstance(payload, dict) or "callers" not in payload:
            raise SolidLSPException(f"blood show --callers failed for {binding}: {proc.stderr[-300:]}")
        root = Path(self.repository_root_path).resolve()
        seg = binding.rsplit(".", 1)[-1].split(" ")[0]
        locations: list[dict] = []
        for caller in payload["callers"]:
            caller_file = caller.get("file")
            if not caller_file:
                continue
            abs_path = Path(caller_file)
            if not abs_path.is_absolute():
                abs_path = root / caller_file
            abs_path = abs_path.resolve()
            try:
                abs_path.relative_to(root)
            except ValueError:
                continue  # caller outside the project root
            caller_line = int(caller["line"]) - 1  # blood reports 1-based lines
            try:
                text_line = abs_path.read_text(encoding="utf-8").splitlines()[caller_line]
            except (OSError, IndexError):
                col = 0
            else:
                match = re.search(rf"\b{re.escape(seg)}\b", text_line)
                col = match.start() if match else 0
            locations.append(
                {
                    "uri": abs_path.as_uri(),
                    "range": {
                        "start": {"line": caller_line, "character": col},
                        "end": {"line": caller_line, "character": col + len(seg)},
                    },
                }
            )
        return locations

    def is_ignored_path(
        self,
        relative_path: str,
        ignore_unsupported_files: bool = True,
        dir_entry=None,
        check_path_for_ignored_dirnames: bool = True,
    ) -> bool:
        """Never ignore paths inside the std source root (defends std against project ignore
        patterns: Serena's gitignore spec is applied to the ``..``-relative std paths)."""
        if self._std_root is not None:
            abs_path = os.path.abspath(os.path.join(self.repository_root_path, relative_path))
            if abs_path == str(self._std_root) or abs_path.startswith(str(self._std_root) + os.sep):
                return False
        return super().is_ignored_path(
            relative_path, ignore_unsupported_files, dir_entry, check_path_for_ignored_dirnames
        )

    def is_ignored_dirname(self, dirname: str) -> bool:
        return super().is_ignored_dirname(dirname) or dirname in _WARM_UP_SKIP_DIRS
