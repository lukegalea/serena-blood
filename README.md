# serena-blood

An out-of-tree [Serena](https://github.com/oraios/serena)/SolidLSP language-server adapter for the [Blood](https://github.com/anomalyco/blood) programming language: registers a Blood language server (the standalone `blood-language-server`, or the compiler's built-in `blood lsp`) through Serena's `solidlsp.language_server_registration` entry-point group, and documents how to drive it from coding agents such as [pi](https://github.com/earendil-works/pi).

**Backends**

- `standalone` (default): [`blood-language-server`](https://github.com/LegacyCodeHQ/vscode-blood/releases) v0.0.24, downloaded SHA-256-pinned on first use — full LSP surface including workspace-wide references.
- `compiler`: `blood lsp` — diagnostics, hover, definition, document symbols; no references (clear error contract).

**Quick start**

```sh
curl -fsSL https://blood-lang.org/install.sh | sh -s -- --version 0.0.26
uv tool install -p 3.13 serena-agent --with "git+https://github.com/lukegalea/serena-blood"
serena-blood doctor
```

Full docs: **[install](docs/install.md)** · **[usage](docs/usage.md)** (Serena project.yml, pi `.pi/mcp.json` with `"exposure": "direct"`, settings reference) · **[benchmark](docs/bench/index.md)** (pi × DeepSeek V4.1 Flash building a Bloodshot film, with vs without symbol tools).

**Tests**: `uv run pytest -m blood -v` — 20 exact-assertion tests over both backends. CI: [![ci](https://github.com/lukegalea/serena-blood/actions/workflows/ci.yml/badge.svg)](https://github.com/lukegalea/serena-blood/actions/workflows/ci.yml)

MIT licensed. Blood toolchain pinned at 0.0.26; Blood releases almost daily and may break without notice.

## Releasing

The repo stays private until the owner flips it public:

```sh
gh repo edit lukegalea/serena-blood --visibility public --accept-visibility-change-consequences
# then publish to PyPI if desired:
uv build && uv publish
# and enable GitHub Pages for the docs site:
gh api -X POST repos/lukegalea/serena-blood/pages -f build_type=legacy -f 'source[branch]=main' -f 'source[path]=/docs'
```

Note: GitHub Pages from a private repo requires GitHub Pro/Team+; if Pages is rejected, enable it after the public flip (the `docs/` tree is static and renders as-is).
