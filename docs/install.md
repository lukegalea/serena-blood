# Install

## Prerequisites

- Python 3.11–3.14 (3.13 recommended)
- A Blood toolchain (only needed for the `compiler` backend and for Blood projects in general):

  ```sh
  curl -fsSL https://blood-lang.org/install.sh | sh -s -- --version 0.0.26
  ```

## Install Serena with the adapter

```sh
uv tool install -p 3.13 serena-agent --with "git+https://github.com/lukegalea/serena-blood"
```

Until the package is published to PyPI, use the git form above. After the PyPI release exists, `uv tool install -p 3.13 serena-agent --with serena-blood` is enough.

The adapter registers itself through Serena's `solidlsp.language_server_registration` entry-point group the moment Serena runs.

## The standalone language server

The default backend uses [`blood-language-server`](https://github.com/LegacyCodeHQ/vscode-blood/releases) v0.0.24 (Rust, from the vscode-blood project). Serena downloads it on first project start into:

- `$SERENA_BLOOD_HOME` if set, otherwise
- `$XDG_CACHE_HOME/serena-blood` (default `~/.cache/serena-blood`)

The archive is SHA-256 pinned (`x86_64-unknown-linux-gnu`: `b9bf2606…`, plus the aarch64/darwin/windows targets; see `src/serena_blood/standalone.py`). If you prefer a manual install, download the binary yourself and point `ls_specific_settings.blood.ls_path` at it.

Prefetch it ahead of time:

```sh
serena-blood install            # default cache
serena-blood install --dir .serena-blood   # repo-local cache
```

## Verify

```sh
serena-blood doctor
```

prints the registry resolution, resolved binaries (`blood --version`), and the exact launch command per backend. With `--project <path>` it also starts the language server on that project and reports the startup time (initialize + first document symbols; ≈7 s cold on the 115-file Bloodshot workspace on a Threadripper 3960X):

```sh
serena-blood doctor --project ~/path/to/blood-project
```

## CI

The repo's [CI workflow](https://github.com/lukegalea/serena-blood/blob/main/.github/workflows/ci.yml) runs the full pytest suite (both backends) against Blood 0.0.26 on every push.
