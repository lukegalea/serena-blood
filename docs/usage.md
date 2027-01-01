# Usage

Serena discovers the adapter automatically once installed; a Blood project then only needs to opt in.

## Serena project configuration

In your Blood project, add `.serena/project.yml`:

```yaml
project_name: my_blood_project
language_servers:
  - blood
```

Start the MCP server:

```sh
serena start-mcp-server --project /path/to/my_blood_project
# or the bundled wrapper:
serena-blood start --project /path/to/my_blood_project
```

## pi (coding agent)

pi has built-in MCP support. In the project, add `.pi/mcp.json`:

```json
{
  "mcpServers": {
    "serena": {
      "command": "/home/YOU/.local/bin/serena",
      "args": ["start-mcp-server", "--project", "/abs/path/to/project", "--context", "ide", "--transport", "stdio"],
      "exposure": "direct",
      "timeout": 120
    }
  }
}
```

`"exposure": "direct"` matters: pi's default keeps MCP tools out of the model's tool list (codemode), which would hide the symbol tools. `--context ide` tells Serena that the host agent already provides file/shell tools.

pi must trust the project to load project-local MCP config: start it with `pi -a ...` (per-run approval) or save the decision with `/trust` (stored in `~/.pi/agent/trust.json`).

Verify:

```sh
pi mcp list   # should list mcp__serena__get_symbols_overview, find_symbol, find_referencing_symbols, ...
```

## Other MCP clients

Any stdio MCP client works with the same command:

```
<serena binary> start-mcp-server --project <abs path> --context ide --transport stdio
```

## Settings reference

All settings live under `ls_specific_settings.blood` in `.serena/project.yml` (or the `ls_specific_settings` passed to SolidLSP):

| setting | default | meaning |
|---|---|---|
| `backend` | `standalone` | `standalone` (blood-language-server) or `compiler` (`blood lsp`) |
| `compiler_path` | *(unset)* | `BLOOD_COMPILER` env for the standalone server; set to `""` to disable its compiler integration |
| `standalone_version` | `0.0.30` | blood-language-server release tag to download |
| `standalone_sha256` | *(pinned)* | expected SHA-256 of the release archive (required when `standalone_version` differs from the pinned one) |
| `ls_path` | *(auto)* | path to the server binary, bypassing the managed download |
| `ls_base_cmd` | *(auto)* | full override of the base launch command (list of strings) |
| `ls_args` | *(auto)* | override of the arguments added to the base command |
| `ls_extra_args` | `[]` | extra arguments appended to the launch command |
| `initializationOptions` | `{}` | merged into the LSP `initialize` request |
| `std` | `true` | download and index the Blood std sources (standalone backend only) |
| `std_version` | *(auto)* | std version to index; default resolves the `toolchain` pin in `workspace.blood`/`package.blood`, else the installed `blood --version` |
| `std_dir` | *(auto)* | parent cache directory for the std sources (default `~/.serena-blood`; avoid `.cache` paths — indexers skip them) |
| `references_provider` | `auto` | `auto` / `index` / `compiler` — `compiler` resolves references via `blood show --callers` even on the `blood lsp` backend |

Example:

```yaml
ls_specific_settings:
  blood:
    backend: standalone
    ls_path: /usr/local/bin/blood-language-server
```

## Limitations

- **Compiler-backend references are compiler-exact edges.** `blood lsp` has no native `textDocument/references`; by default (`references_provider: auto`) the adapter resolves references through `blood show --callers --kind all --json`, which records direct call/type edges and reports each caller's *enclosing binding* line (not the exact call-site line/column). Set `references_provider: index` to force the standalone-style error instead, or use the standalone backend (default) for full LSP references.
- **Std indexing is network-dependent, and path-addressed tools cannot address std paths.** Std sources are fetched once per version from the release tag archive (~55 MB) into `~/.serena-blood/`; if the fetch fails (offline, unknown toolchain pin), the server starts without std and logs a warning — set `std_version` explicitly or `std: false` to control this. Symbol-tree tools (`find_symbol`, `request_definition`, `request_full_symbol_tree`) reach std symbols, but tools that take a path (`get_symbols_overview`, `find_file`-style listing) reject std paths as outside the project root.
- **Manifests parse as manifests.** `package.blood` / `workspace.blood` are Blood-literal config files with the `.blood` extension; the language server handles them, but don't expect rich symbol information there.
- **Statement-level symbol ranges are synthesized** for the standalone backend: it reports name-only ranges, and the adapter extends them to the full definition by brace matching (string-literal and `//`-comment aware). Pathological unbalanced braces inside string literals can confuse the extension; the compiler backend is unaffected.
