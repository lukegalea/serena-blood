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

Anecdotal benchmark (n=5, single machine): pi × DeepSeek V4.1 Flash building a [Bloodshot](https://github.com/anomalyco/Bloodshot) film. Full numbers: [benchmark](bench/index.md).

## Status

- Blood toolchain pinned at 0.0.26; Blood releases almost daily and may break without notice.
- The compiler backend cannot find references (`blood lsp` has no reference support); the standalone backend is the default for that reason.
- The Blood standard library ships as a binary store (`std-store/sysroot.k2`) and is not indexable — use `blood show --sig` / `blood map --sig` for std lookups.
