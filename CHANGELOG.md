# Changelog

## 0.1.0 — 2026-12-29

- Initial release: `serena_blood` adapter registering a Blood language server with Serena/SolidLSP via the `solidlsp.language_server_registration` entry-point group.
- Two backends: `standalone` (blood-language-server v0.0.24, SHA-256-pinned download, workspace-wide references) and `compiler` (`blood lsp`; diagnostics/hover/definition/document symbols, no references — explicit error contract).
- Standalone backend: synthesized statement-level symbol ranges (name-only upstream) enabling `replace_symbol_body` / `insert_after_symbol` / `insert_before_symbol`.
- `serena-blood` CLI: `install`, `doctor [--project]`, `start`.
- pytest suite (20 tests, both backends) with exact assertions; Blood fixture project validated by `blood check` / `blood test`.
- pi MCP wiring, Bloodshot title-card benchmark (pi × DeepSeek V4.1 Flash, n=5 interleaved), docs site, CI workflow.
