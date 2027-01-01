"""Download and cache the standalone ``blood-language-server`` binary.

The Rust standalone server shipped with LegacyCodeHQ/vscode-blood provides the
full LSP surface (references, rename, completion, ...) that the compiler's
built-in ``blood lsp`` lacks. Upstream release assets carry no checksums, so
this module pins the SHA-256 of every archive it downloads and refuses to
install a version it has no hash for.
"""

import hashlib
import json
import os
import platform
import re
import shutil
import tarfile
import tempfile
import zipfile
from pathlib import Path

from solidlsp.ls_exceptions import SolidLSPException

STANDALONE_VERSION = "0.0.30"

RELEASE_URL_FMT = "https://github.com/LegacyCodeHQ/vscode-blood/releases/download/blood-language-server%2Fv{version}/blood-language-server-{target}.{ext}"

STANDALONE_SHA256: dict[str, str] = {
    "x86_64-unknown-linux-gnu": "19194556c36e58455f909340a8b8ab91265686f74b7f649d8fba19bec1e5cdd2",
    "aarch64-unknown-linux-gnu": "eca2bb07b4e373ff64e3bf0b446d8990054106a44200e99c5529c5483eb87ff3",
    "aarch64-apple-darwin": "2360743ca6865c1d95b90c6454d02ea30db2407ef2206ea14cd2bda9126f896e",
    "x86_64-apple-darwin": "e8f6561d6d66d7147025e2f6487293f26220028718c6626c8e4a79a9aa3ea64f",
    "x86_64-pc-windows-msvc": "19ccdf871c4b5f8d9b69b3821caeb0686c6967e521b8c03b8ec303a8d4211504",
}


def default_install_dir() -> Path:
    """Install dir for the standalone binary: $SERENA_BLOOD_HOME or the user cache."""
    env = os.environ.get("SERENA_BLOOD_HOME")
    if env:
        return Path(env).expanduser()
    cache = os.environ.get("XDG_CACHE_HOME", os.path.join("~", ".cache"))
    return Path(cache).expanduser() / "serena-blood"


def target() -> str:
    """Rust release target triple for the current machine."""
    system = platform.system()
    machine = platform.machine().lower()
    if system == "Linux" and machine in ("x86_64", "amd64"):
        return "x86_64-unknown-linux-gnu"
    if system == "Linux" and machine in ("aarch64", "arm64"):
        return "aarch64-unknown-linux-gnu"
    if system == "Darwin" and machine in ("x86_64", "amd64"):
        return "x86_64-apple-darwin"
    if system == "Darwin" and machine in ("aarch64", "arm64"):
        return "aarch64-apple-darwin"
    if system == "Windows" and machine in ("x86_64", "amd64"):
        return "x86_64-pc-windows-msvc"
    raise SolidLSPException(f"unsupported platform for blood-language-server: {system}/{machine}")


def _binary_name(target_triple: str) -> str:
    return "blood-language-server.exe" if target_triple.endswith("windows-msvc") else "blood-language-server"


def _download(url: str, dest: Path) -> None:
    import urllib.request

    try:
        with urllib.request.urlopen(url, timeout=120) as response, dest.open("wb") as f:
            shutil.copyfileobj(response, f)
    except Exception as e:
        raise SolidLSPException(
            f"failed to download {url}: {e}. Install blood-language-server manually from "
            f"https://github.com/LegacyCodeHQ/vscode-blood/releases (tag blood-language-server/v{STANDALONE_VERSION}) "
            f"and point ls_specific_settings.blood.ls_path at the binary."
        ) from e


def _sha256_of(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


def _extract_member(archive: Path, target_triple: str, member_name: str, dest: Path) -> None:
    """Extract exactly the single binary member from the archive to ``dest`` atomically."""
    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(dest.parent), prefix=".bls-", suffix=".tmp")
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as f:
            if archive.name.endswith(".zip"):
                with zipfile.ZipFile(archive) as zf:
                    names = zf.namelist()
                    if names != [member_name]:
                        raise SolidLSPException(f"unexpected archive layout in {archive.name}: {names}")
                    with zf.open(member_name) as src:
                        shutil.copyfileobj(src, f)
            else:
                with tarfile.open(archive, "r:gz") as tf:
                    member = tf.extractfile(member_name)
                    if member is None:
                        raise SolidLSPException(f"archive {archive.name} has no member {member_name!r}")
                    shutil.copyfileobj(member, f)
        os.chmod(tmp, 0o755)
        os.replace(tmp, dest)
    except Exception:
        tmp.unlink(missing_ok=True)
        raise


def ensure_standalone(
    version: str = STANDALONE_VERSION, sha256_override: str | None = None, install_dir: Path | None = None
) -> Path:
    """Return the path to the standalone blood-language-server binary, downloading it if needed.

    :param version: standalone server version (matches a vscode-blood release tag)
    :param sha256_override: expected SHA-256 of the archive; required when ``version`` differs
        from the pinned :data:`STANDALONE_VERSION`
    :param install_dir: cache directory; defaults to :func:`default_install_dir`
    """
    target_triple = target()
    archive_ext = "zip" if target_triple.endswith("windows-msvc") else "tar.gz"
    url = RELEASE_URL_FMT.format(version=version, target=target_triple, ext=archive_ext)

    expected_sha = sha256_override
    if expected_sha is None:
        if version != STANDALONE_VERSION:
            raise SolidLSPException(
                f"no sha256 pinned for blood-language-server v{version}; "
                f"set ls_specific_settings.blood.standalone_sha256"
            )
        expected_sha = STANDALONE_SHA256[target_triple]

    install_dir = Path(install_dir) if install_dir is not None else default_install_dir()
    dest = install_dir / f"blood-language-server-v{version}" / _binary_name(target_triple)
    if dest.is_file() and os.access(dest, os.X_OK):
        return dest

    dest.parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(dest.parent), prefix=".bls-dl-", suffix=f".{archive_ext}")
    os.close(fd)
    archive = Path(tmp_name)
    try:
        _download(url, archive)
        actual_sha = _sha256_of(archive)
        if actual_sha != expected_sha:
            raise SolidLSPException(
                f"sha256 mismatch for blood-language-server v{version} ({target_triple}): "
                f"expected {expected_sha}, got {actual_sha} ({url})"
            )
        _extract_member(archive, target_triple, _binary_name(target_triple), dest)
    finally:
        archive.unlink(missing_ok=True)
    return dest


STD_TARBALL_URL_FMT = "https://github.com/anomalyco/blood/archive/refs/tags/v{version}.tar.gz"


def default_std_dir(version: str) -> Path:
    """Default std source cache dir for ``version``: $SERENA_BLOOD_HOME or ``~/.serena-blood``.

    Deliberately not ``default_install_dir()``: its default (``~/.cache/serena-blood``) contains
    a ``.cache`` component, which both SolidLSP and the standalone server skip when indexing.
    """
    env = os.environ.get("SERENA_BLOOD_HOME", "~/.serena-blood")
    return Path(env).expanduser() / f"std-v{version}"


def ensure_std(version: str, install_dir: Path | None = None) -> Path:
    """Download the Blood std sources for ``version``; return the directory holding ``std/**.blood``.

    ``install_dir`` is the parent cache directory (defaults to :func:`default_std_dir`'s parent).
    The tree is extracted to a temp dir and atomically moved into place, gated by a ``.complete``
    marker, so a partially-extracted std is never used.
    """
    parent = Path(install_dir).expanduser() if install_dir is not None else default_std_dir(version).parent
    final = parent / f"std-v{version}"
    if (final / ".complete").is_file():
        return final

    url = STD_TARBALL_URL_FMT.format(version=version)
    import urllib.error
    import urllib.request

    parent.mkdir(parents=True, exist_ok=True)
    fd, tmp_name = tempfile.mkstemp(dir=str(parent), prefix=".std-dl-", suffix=".tar.gz")
    os.close(fd)
    archive = Path(tmp_name)
    tmpdir = Path(tempfile.mkdtemp(dir=str(parent), prefix=".std-extract-"))
    try:
        try:
            with urllib.request.urlopen(url, timeout=600) as response, archive.open("wb") as f:
                shutil.copyfileobj(response, f)
        except urllib.error.HTTPError as e:
            if e.code == 404:
                raise SolidLSPException(
                    f"failed to fetch Blood std sources v{version}: HTTP 404 — tag v{version} has no release "
                    "archive; set ls_specific_settings.blood.std_version or std: false"
                ) from e
            raise SolidLSPException(
                f"failed to fetch Blood std sources v{version}: {e}; set ls_specific_settings.blood.std_version or std: false"
            ) from e
        except Exception as e:
            raise SolidLSPException(
                f"failed to fetch Blood std sources v{version}: {e}; set ls_specific_settings.blood.std_version or std: false"
            ) from e

        member_re = re.compile(r"^[^/]+/(std/.+\.blood)$")
        count = 0
        with tarfile.open(archive, "r:gz") as tf:
            for member in tf:
                if not member.isfile():
                    continue
                match = member_re.match(member.name)
                if not match or match.group(1).endswith("_tests.blood"):
                    continue
                rel = match.group(1)
                src = tf.extractfile(member)
                if src is None:  # pragma: no cover — isfile() members always have content
                    raise SolidLSPException(f"archive member {member.name!r} is not a regular file")
                dest = tmpdir / rel
                dest.parent.mkdir(parents=True, exist_ok=True)
                dest.write_bytes(src.read())
                count += 1
        if count == 0:
            raise SolidLSPException(f"failed to fetch Blood std sources v{version}: no std/*.blood files in {url}")
        (tmpdir / ".complete").write_text(json.dumps({"version": version, "files": count}))
        if final.exists():
            shutil.rmtree(final)
        os.replace(tmpdir, final)
    finally:
        archive.unlink(missing_ok=True)
        shutil.rmtree(tmpdir, ignore_errors=True)
    return final
