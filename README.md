# serena-blood

An out-of-tree [Serena](https://github.com/oraios/serena)/SolidLSP language-server adapter for the [Blood](https://github.com/anomalyco/blood) programming language: registers a Blood language server (the standalone `blood-language-server`, or the compiler's built-in `blood lsp`) through Serena's `solidlsp.language_server_registration` entry-point group, and documents how to drive it from coding agents such as [pi](https://github.com/earendil-works/pi).

**Backends**

- `standalone` (default): [`blood-language-server`](https://github.com/LegacyCodeHQ/vscode-blood/releases) v0.0.30, downloaded SHA-256-pinned on first use — full LSP surface including workspace-wide references, plus **Blood std indexing**: std sources for the pinned toolchain version are fetched from the release tag archive into `~/.serena-blood/` and indexed as an extra workspace folder, so `find_symbol` / `request_definition` reach std symbols with compiler docs.
- `compiler`: `blood lsp` — diagnostics, hover, definition, document symbols; references are resolved through `blood show --callers` (compiler-exact direct call/type edges, `references_provider` configurable).

**Quick start**

```sh
curl -fsSL https://blood-lang.org/install.sh | sh -s -- --version 0.0.30
uv tool install -p 3.13 serena-agent --with "git+https://github.com/lukegalea/serena-blood"
serena-blood doctor
```

Full docs: **[install](docs/install.md)** · **[usage](docs/usage.md)** (Serena project.yml, pi `.pi/mcp.json` with `"exposure": "direct"`, settings reference) · **[benchmark](docs/bench/index.md)** (pi × DeepSeek V4.1 Flash building a Bloodshot film, with vs without symbol tools).

**Tests**: `uv run pytest -m blood -v` — 27 exact-assertion tests over both backends. CI: [![ci](https://github.com/lukegalea/serena-blood/actions/workflows/ci.yml/badge.svg)](https://github.com/lukegalea/serena-blood/actions/workflows/ci.yml)

MIT licensed. Blood toolchain pinned at 0.0.30; Blood releases almost daily and may break without notice.

## Contributing

Bug reports, usage questions, and PRs are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md).
