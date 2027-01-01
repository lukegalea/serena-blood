# Changelog

## 0.2.1 — 2027-01-01

- Blood toolchain and language-server pins moved to v0.0.30: `blood` toolchain (CI, env setup, docs), standalone `blood-language-server` v0.0.30 (SHA-256 re-verified for all five targets), std fixture at 0.0.30. Suite (27 tests, both backends), `blood check`/`blood test` fixture, and lint pass on 0.0.30.

## 0.2.0 — 2026-12-30

- Blood std sources: downloaded per toolchain version from the release tag archive (tests excluded) into `~/.serena-blood/`, indexed as an extra workspace folder on the standalone backend; `request_definition` and `find_symbol` reach std symbols with compiler docs. Enabled by default; `ls_specific_settings.blood.std` / `std_version` / `std_dir` override. `serena-blood std install` and a `doctor` std line manage the cache.
- Compiler backend references: `find_referencing_symbols` now works on `blood lsp` via `blood show --callers` (compiler-exact direct call/type edges; caller lines point at the enclosing binding). `ls_specific_settings.blood.references_provider` selects `auto` / `index` / `compiler`.
- Fixed: the first benchmark was invalid (Serena tools never invoked in the serena arm); replaced by a three-arm run (baseline / serena / serena-only) that records Serena tool-call counts per run. The serena-only arm cuts median total tokens 39% and peak context 21% vs baseline; wall time is variance-dominated.

## 0.1.0 — 2026-12-29

- Initial release: `serena_blood` adapter registering a Blood language server with Serena/SolidLSP via the `solidlsp.language_server_registration` entry-point group.
- Two backends: `standalone` (blood-language-server v0.0.24, SHA-256-pinned download, workspace-wide references) and `compiler` (`blood lsp`; diagnostics/hover/definition/document symbols, no references — explicit error contract).
- Standalone backend: synthesized statement-level symbol ranges (name-only upstream) enabling `replace_symbol_body` / `insert_after_symbol` / `insert_before_symbol`.
- `serena-blood` CLI: `install`, `doctor [--project]`, `start`.
- pytest suite (20 tests, both backends) with exact assertions; Blood fixture project validated by `blood check` / `blood test`.
- pi MCP wiring, Bloodshot title-card benchmark (pi × DeepSeek V4.1 Flash, n=5 interleaved), docs site, CI workflow.
