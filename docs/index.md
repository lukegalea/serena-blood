# serena-blood

`serena-blood` is an out-of-tree [Serena](https://github.com/oraios/serena)/SolidLSP adapter for the [Blood](https://github.com/anomalyco/blood) programming language. It registers a Blood language server through Serena's official extension point (`solidlsp.language_server_registration` entry-point group), so every Serena-based coding agent — including the [pi](https://github.com/earendil-works/pi) coding agent via MCP — gets symbol-level navigation and editing for `.blood` files: `get_symbols_overview`, `find_symbol`, `find_referencing_symbols`, `replace_symbol_body`, `insert_after_symbol`, `insert_before_symbol`.

Two backends are supported:

| backend | binary | references | notes |
|---|---|---|---|
| `standalone` (default) | [`blood-language-server`](https://github.com/LegacyCodeHQ/vscode-blood/releases) (downloaded, hash-pinned) | yes (workspace-wide) | full LSP surface |
| `compiler` | `blood lsp` (ships with the Blood toolchain) | **no** | diagnostics, hover, definition, document symbols |

## 60-second install

```sh
# 1. Blood toolchain
curl -fsSL https://blood-lang.org/install.sh | sh -s -- --version 0.0.26

# 2. Serena with the adapter
uv tool install -p 3.13 serena-agent --with "git+https://github.com/lukegalea/serena-blood"

# 3. Check
serena-blood doctor
```

The first project start downloads `blood-language-server` v0.0.24 (SHA-256 pinned) into your cache. Details: [install](install.md), [usage](usage.md).

## Does it help agents?

{% include_relative bench/summary.md %}

Anecdotal benchmark (n=5 per arm, three arms interleaved, single machine): pi × DeepSeek V4.1 Flash building a [Bloodshot](https://github.com/anomalyco/Bloodshot) film; all arms went 5/5, and median wall time is variance-dominated (baseline 388 s, serena 412 s, serena-only 382 s, with min–max spans up to 20×) — treat it as noise. The signal is context: serena-only (symbol tools replacing `read`, median 1 Serena call/run) used 39% fewer total tokens (167k vs 275k) and 21% lower peak context (22.8k vs 29.0k) than baseline with the tightest wall spread, while the serena arm (symbol tools beside `read`) invoked the symbol tools only ~1×/run and matched baseline's token profile. An earlier two-arm run was discarded: the serena arm never invoked the symbol tools, so its numbers measured LLM variance, not Serena. Full numbers: [benchmark](bench/index.md).

## Status

- Blood toolchain pinned at 0.0.26; Blood releases almost daily and may break without notice.
- References: the compiler backend resolves them through `blood show --callers` (compiler-exact direct call/type edges; callers point at the enclosing binding line), and the standalone backend serves full workspace-wide references.
- The Blood standard library ships as a binary store, but the release tags carry indexable sources: the adapter downloads them per toolchain version into `~/.serena-blood/` and indexes std as an extra workspace folder by default (`blood show --sig` / `blood map --sig` remain the CLI route). Note: path-addressed tools such as `get_symbols_overview` cannot address std paths; use `find_symbol` / `request_definition`.
