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
| `standalone_version` | `0.0.24` | blood-language-server release tag to download |
| `standalone_sha256` | *(pinned)* | expected SHA-256 of the release archive (required when `standalone_version` differs from the pinned one) |
| `ls_path` | *(auto)* | path to the server binary, bypassing the managed download |
| `ls_base_cmd` | *(auto)* | full override of the base launch command (list of strings) |
| `ls_args` | *(auto)* | override of the arguments added to the base command |
| `ls_extra_args` | `[]` | extra arguments appended to the launch command |
| `initializationOptions` | `{}` | merged into the LSP `initialize` request |

Example:

```yaml
ls_specific_settings:
  blood:
    backend: standalone
    ls_path: /usr/local/bin/blood-language-server
```

## Limitations

- **Compiler backend has no references.** `blood lsp` implements diagnostics, hover, definition, documentSymbol, foldingRange and workspace/symbol, but not `textDocument/references`. Asking for references with this backend raises a clear `SolidLSPException` telling you to switch backends. The standalone backend (default) provides workspace-wide references.
- **The std library is not indexable.** Blood ships its standard library as `std-store/sysroot.k2` (binary), so symbol tools only see your own sources. Use `blood show --sig <path>` / `blood map --sig` for std lookups.
- **Manifests parse as manifests.** `package.blood` / `workspace.blood` are Blood-literal config files with the `.blood` extension; the language server handles them, but don't expect rich symbol information there.
- **Statement-level symbol ranges are synthesized** for the standalone backend: it reports name-only ranges, and the adapter extends them to the full definition by brace matching (string-literal and `//`-comment aware). Pathological unbalanced braces inside string literals can confuse the extension; the compiler backend is unaffected.
