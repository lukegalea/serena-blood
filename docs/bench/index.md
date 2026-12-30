# Benchmark: bloodshot-title-card

pi agent builds a Bloodshot title-card film with the DeepSeek V4.1 Flash model,
across three arms: plain file tools (baseline), the Serena symbol tools added (serena),
and the Serena symbol tools replacing read (serena-only).
Gates: `./scripts/bloodshot verify bench_title` reports CLEAN and the f30 still renders at 1920×1080.

| arm | success | Serena calls (median) | wall s (median, min–max) | peak ctx tokens (median) | tokens (median) | cost $ (median) | input / cacheRead / output (median) |
|---|---|---|---|---|---|---|---|
| baseline (file tools) | 5/5 | 0.0 | 388.3 (42.2–821.7) | 28,985.0 | 274,578.0 (150,019.0–478,046.0) | 0.0112 | 27,186.0 / 198,784.0 / 7,651.0 |
| serena (symbol tools) | 5/5 | 1.0 | 412.2 (24.4–938.4) | 29,128.0 | 255,628.0 (204,951.0–516,834.0) | 0.0095 | 28,529.0 / 218,902.0 / 6,658.0 |
| serena-only (symbol tools replace read) | 5/5 | 1.0 | 382.4 (362.9–418.2) | 22,769.0 | 167,260.0 (141,051.0–197,701.0) | 0.0060 | 18,513.0 / 143,104.0 / 4,876.0 |

Serena-arm runs with zero Serena tool calls: 0.

## Tool mix

- **baseline (file tools)**: `bash` ×67, `read` ×29, `grep` ×1
- **serena (symbol tools)**: `bash` ×58, `read` ×18, `mcp__serena__initial_instructions` ×5, `ls` ×1, `grep` ×1, `find` ×1
- **serena-only (symbol tools replace read)**: `bash` ×55, `mcp__serena__initial_instructions` ×5, `mcp__serena__get_symbols_overview` ×2

Timed out runs: 0. Tool errors: 8.

**Anecdotal results: n=5 per arm, three arms interleaved, single machine (Threadripper 3960X, RTX 2080 Ti). Not a controlled study.**

Charts: [wall time](wall-time.svg) · [tokens](tokens.svg) · [tool mix](tool-mix.svg) · [raw results](results.json)

Exact commands: `pi --mode json --model openrouter/deepseek/deepseek-v4.1-flash --thinking medium -ne -e builtin:mcp --skill <workspace>/skills/bloodshot -np --no-themes --tools <tools> --session-dir <run>/sessions -a [--no-mcp] -- <task>`; scenario in `bench/scenarios/bloodshot-title-card.json`, runner in `bench/run.py`.
