# Contributing to serena-blood

Bug reports, usage questions, and pull requests are all welcome — this is an out-of-tree adapter, so most friction lives at the boundary between Serena/SolidLSP and a fast-moving Blood toolchain.

## Reporting a bug

Open a [GitHub issue](https://github.com/lukegalea/serena-blood/issues) with:

- Your Blood toolchain version (`blood --version`) and which backend you use (`standalone` or `compiler`).
- Serena/SolidLSP version (`uv tool list` or `pip show serena-agent`).
- The smallest `.serena/project.yml` (or `ls_specific_settings`) that reproduces the problem.
- For startup failures: the output of `serena-blood doctor [--project <path>]`.

Blood releases almost daily; if an upgrade broke the adapter, say which version worked last — pins are cheap, bisects are not.

## Pull requests

1. Fork, branch off `main`.
2. `devenv shell` gives you the pinned Blood toolchain (0.0.26) on PATH; otherwise install Blood and keep `blood` on `PATH` — the compiler-backend tests skip without it.
3. `uv sync` to set up the Python environment (Python 3.11–3.14).
4. Run the suite: `uv run pytest -m blood -v`. Tests are exact-assertion contract tests over live language-server processes; a new feature should pin observable behaviour (what a consumer observes), not internals.
5. `uvx ruff check . && uvx ruff format .` before committing.
6. Update `docs/usage.md` (settings reference / limitations) and `CHANGELOG.md` when behaviour changes.

## Versioning notes

- The adapter pins `blood-language-server` (standalone backend) by version and SHA-256; bumping the pin is a normal PR but must update `STANDALONE_VERSION`/`STANDALONE_SHA256` together.
- Std sources are cached per version under `~/.serena-blood/` and fetched from Blood release-tag archives; tests download once per session.
- The benchmark (`bench/`) hits the OpenRouter API and is not run in CI; do not include benchmark reruns in unrelated PRs.
