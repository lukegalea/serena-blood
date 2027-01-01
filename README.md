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

**Results** — three-arm benchmark, n=5 per arm, interleaved, single machine (Threadripper 3960X / RTX 2080 Ti): pi × DeepSeek V4.1 Flash builds a Bloodshot title-card film; success 5/5 in every arm.

| arm | Serena calls (median) | wall s (median) | peak ctx tokens (median) | total tokens (median) | cost $ (median) |
|---|---|---|---|---|---|
| baseline (file tools) | 0 | 388.3 | 28,985 | 274,578 | 0.0112 |
| serena (symbol tools + read) | 1 | 412.2 | 29,128 | 255,628 | 0.0095 |
| serena-only (symbol tools replace read) | 1 | 382.4 | **22,769** | **167,260** | **0.0060** |

- **serena-only vs baseline: −39% total tokens, −21% peak context, −46% cost**, success unchanged (5/5).
- Adding the symbol tools alongside `read` barely moves the needle (−7% tokens); replacing the read/grep loop with `get_symbols_overview` / `find_symbol` is where the win is.
- Wall time is variance-dominated (medians 382–412 s; baseline range 42–822 s) — no wall-clock speedup claim.
- n=5, one task, one machine — an anecdote, not a controlled study. Full data and charts: [docs/bench/index.md](docs/bench/index.md).

**Tests**: `uv run pytest -m blood -v` — 27 exact-assertion tests over both backends. CI: [![ci](https://github.com/lukegalea/serena-blood/actions/workflows/ci.yml/badge.svg)](https://github.com/lukegalea/serena-blood/actions/workflows/ci.yml)

MIT licensed. Blood toolchain pinned at 0.0.30; Blood releases almost daily and may break without notice.

## Contributing

Bug reports, usage questions, and PRs are welcome — see [CONTRIBUTING.md](CONTRIBUTING.md).
