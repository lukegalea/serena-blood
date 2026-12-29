# Benchmark: bloodshot-title-card

pi agent builds a Bloodshot title-card film with the DeepSeek V4.1 Flash model,
with plain file tools (baseline) versus the Serena symbol tools (serena).
Gates: `./scripts/bloodshot verify bench_title` reports CLEAN and the f30 still renders at 1920×1080.

| arm | success | wall s (median, min–max) | tokens (median, min–max) | cost $ (median) | tool calls (median) |
|---|---|---|---|---|---|
| baseline (file tools) | 5/5 | 499.0 (110.1–1,061.6) | 2,531,926.0 (1,635,389.0–7,066,451.0) | 0.0455 | 65.0 |
| serena (symbol tools) | 5/5 | 231.8 (173.7–753.8) | 4,507,993.0 (1,780,058.0–5,032,149.0) | 0.0573 | 76.0 |

## Tool mix

- **baseline (file tools)**: `bash` ×271, `read` ×86, `edit` ×8, `write` ×5
- **serena (symbol tools)**: `bash` ×249, `read` ×121, `write` ×5, `edit` ×3

Timed out runs: 0. Tool errors: 18.

**Anecdotal results: n=5 per arm, interleaved on a single machine (Threadripper 3960X, RTX 2080 Ti). Not a controlled study.**

Charts: [wall time](wall-time.svg) · [tokens](tokens.svg) · [tool mix](tool-mix.svg) · [raw results](results.json)

Exact commands: `pi --mode json --model openrouter/deepseek/deepseek-v4.1-flash --thinking medium -ne -e builtin:mcp --skill <workspace>/skills/bloodshot -np --no-themes --tools <tools> --session-dir <run>/sessions -a [--no-mcp] -- <task>`; scenario in `bench/scenarios/bloodshot-title-card.json`, runner in `bench/run.py`.
