#!/usr/bin/env python3
"""Aggregate benchmark results into deterministic docs/bench artifacts.

Reads bench/runs/<scenario>/<arm>-<i>/result.json and writes:
  docs/bench/results.json   machine-readable summary
  docs/bench/index.md       full per-arm report
  docs/bench/summary.md     headline table (included by index page via include_relative)
  docs/bench/{wall-time,tokens,tool-mix}.svg  hand-rolled bar charts (640x360)
"""

import argparse
import json
import os
import statistics
import sys
from collections import defaultdict
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent

ARM_LABELS = {
    "baseline": "baseline (file tools)",
    "serena": "serena (symbol tools)",
    "serena_only": "serena-only (symbol tools replace read)",
}
ARM_COLORS = {"baseline": "#9e9e9e", "serena": "#4a7fd4", "serena_only": "#1a7f37"}

CAVEAT = "Anecdotal results: n=5 per arm, three arms interleaved, single machine (Threadripper 3960X, RTX 2080 Ti). Not a controlled study."


def median(values: list[float]) -> float:
    return round(statistics.median(values), 3) if values else 0.0


def minmax(values: list[float]) -> tuple[float, float]:
    return (round(min(values), 3), round(max(values), 3)) if values else (0.0, 0.0)


def fmt(v: float) -> str:
    return f"{v:,.1f}"


def collect(runs_root: Path) -> dict:
    """Collect result.json files via iterdir (glob's stat filtering is unreliable on
    filesystems with incoherent attribute caches)."""
    by_scenario: dict[str, dict[str, list[dict]]] = defaultdict(lambda: defaultdict(list))
    for scenario_dir in sorted(p for p in runs_root.iterdir() if p.is_dir()):
        for run_dir in sorted(p for p in scenario_dir.iterdir() if p.is_dir()):
            result_file = run_dir / "result.json"
            if result_file.is_file():
                result = json.loads(result_file.read_text())
                by_scenario[result["scenario"]][result["arm"]].append(result)
    return by_scenario


def summarize(results: list[dict]) -> dict:
    walls = [r["wall_sec"] for r in results]
    tokens = [float(r["usage"]["totalTokens"]) for r in results]
    costs = [r["usage"]["cost_total"] for r in results]
    tool_counts = [sum(r["tool_calls"].values()) for r in results]
    serena_counts = [float(r["serena_tool_calls"]) for r in results]
    peak_ctx = [float(r["peak_context_tokens"]) for r in results]
    inputs = [float(r["usage"]["input"]) for r in results]
    cache_reads = [float(r["usage"]["cacheRead"]) for r in results]
    outputs = [float(r["usage"]["output"]) for r in results]
    tool_mix: dict[str, int] = defaultdict(int)
    for r in results:
        for name, count in r["tool_calls"].items():
            tool_mix[name] += count
    return {
        "n": len(results),
        "successes": sum(1 for r in results if r["success"]),
        "wall_sec_median": median(walls),
        "wall_sec_minmax": minmax(walls),
        "total_tokens_median": median(tokens),
        "total_tokens_minmax": minmax(tokens),
        "cost_median": round(statistics.median(costs), 4) if costs else 0.0,
        "cost_total": round(sum(costs), 4),
        "tool_calls_median": median([float(c) for c in tool_counts]),
        "serena_calls_median": median(serena_counts),
        "peak_ctx_tokens_median": median(peak_ctx),
        "input_median": median(inputs),
        "cache_read_median": median(cache_reads),
        "output_median": median(outputs),
        "runs_with_zero_serena_calls": sum(1 for r in results if r["serena_tool_calls"] == 0),
        "tool_mix": dict(sorted(tool_mix.items(), key=lambda kv: -kv[1])),
        "turns_median": median([float(r["turns"]) for r in results]),
        "tool_errors": sum(r["tool_errors"] for r in results),
        "timed_out": sum(1 for r in results if r["timed_out"]),
    }


ARM_ITER_ORDER = ("baseline", "serena", "serena_only")


def arm_table_rows(arm_summaries: dict[str, dict]) -> list[str]:
    rows = [
        (
            "| arm | success | Serena calls (median) | wall s (median, min–max) | peak ctx tokens (median) | "
            "tokens (median) | cost $ (median) | input / cacheRead / output (median) |"
        ),
        "|---|---|---|---|---|---|---|---|",
    ]
    for arm in ARM_ITER_ORDER:
        if arm not in arm_summaries:
            continue
        s = arm_summaries[arm]
        wmin, wmax = s["wall_sec_minmax"]
        tmin, tmax = s["total_tokens_minmax"]
        rows.append(
            f"| {ARM_LABELS[arm]} | {s['successes']}/{s['n']} "
            f"| {fmt(s['serena_calls_median'])} "
            f"| {fmt(s['wall_sec_median'])} ({fmt(wmin)}–{fmt(wmax)}) "
            f"| {fmt(s['peak_ctx_tokens_median'])} "
            f"| {fmt(s['total_tokens_median'])} ({fmt(tmin)}–{fmt(tmax)}) "
            f"| {s['cost_median']:.4f} "
            f"| {fmt(s['input_median'])} / {fmt(s['cache_read_median'])} / {fmt(s['output_median'])} |"
        )
    return rows


def svg_bar_chart(
    path: Path, title: str, values: dict[str, float], colors: dict[str, str], value_fmt=lambda v: f"{v:.1f}"
) -> None:
    width, height = 640, 360
    margin_l, margin_b, margin_t = 64, 48, 40

    plot_w = width - margin_l - 24
    plot_h = height - margin_b - margin_t
    vmax = max(values.values(), default=1.0) or 1.0
    vmax *= 1.15
    bar_w = plot_w / max(len(values), 1) * 0.6
    axis_y = margin_t + plot_h
    parts = [
        f'<svg xmlns="http://www.w3.org/2000/svg" width="{width}" height="{height}" viewBox="0 0 {width} {height}" role="img" aria-label="{title}">',
        f"<title>{title}</title>",
        f'<rect width="{width}" height="{height}" fill="white"/>',
        f'<text x="{margin_l}" y="24" font-family="sans-serif" font-size="16" font-weight="bold" fill="#1f2328">{title}</text>',
        f'<line x1="{margin_l}" y1="{axis_y}" x2="{width - 24}" y2="{axis_y}" stroke="#d0d7de" stroke-width="1"/>',
    ]
    for i, (label, value) in enumerate(values.items()):
        x = margin_l + plot_w / len(values) * (i + 0.5) - bar_w / 2
        bar_h = plot_h * (value / vmax)
        y = axis_y - bar_h
        color = colors.get(label, "#777777")
        parts.append(f'<rect x="{x:.1f}" y="{y:.1f}" width="{bar_w:.1f}" height="{bar_h:.1f}" fill="{color}"/>')
        parts.append(
            f'<text x="{x + bar_w / 2:.1f}" y="{y - 6:.1f}" font-family="sans-serif" font-size="13" fill="#1f2328" text-anchor="middle">{value_fmt(value)}</text>'
        )
        parts.append(
            f'<text x="{x + bar_w / 2:.1f}" y="{axis_y + 18:.1f}" font-family="sans-serif" font-size="12" fill="#57606a" text-anchor="middle">{ARM_LABELS.get(label, label)}</text>'
        )
    parts.append("</svg>")
    path.write_text("\n".join(parts) + "\n")


def svg_tool_mix(path: Path, tool_mixes: dict[str, dict[str, int]], top: int = 8) -> None:
    width, height = 640, 360
    margin_l, margin_b, margin_t = 64, 48, 40
    plot_w = width - margin_l - 24
    plot_h = height - margin_b - margin_t
    totals = {arm: sum(mix.values()) for arm, mix in tool_mixes.items()}
    vmax = max(totals.values(), default=1.0) or 1.0
    vmax *= 1.15
    bar_w = plot_w / max(len(tool_mixes), 1) * 0.6
    names = sorted(
        {t for mix in tool_mixes.values() for t in mix},
        key=lambda t: (-sum(m.get(t, 0) for m in tool_mixes.values()), t),
    )[:top]
    palette = ["#1f6feb", "#8250df", "#bf3989", "#d4a72c", "#1a7f37", "#cf222e", "#57606a", "#0969da"]
    axis_y = margin_t + plot_h
    parts = [
        '<svg xmlns="http://www.w3.org/2000/svg" width="640" height="360" viewBox="0 0 640 360" role="img" aria-label="tool mix">',
        "<title>Tool call mix by arm</title>",
        '<rect width="640" height="360" fill="white"/>',
        f'<text x="{margin_l}" y="24" font-family="sans-serif" font-size="16" font-weight="bold" fill="#1f2328">Tool calls (total per arm)</text>',
        f'<line x1="{margin_l}" y1="{axis_y}" x2="{width - 24}" y2="{axis_y}" stroke="#d0d7de" stroke-width="1"/>',
    ]
    for i, (arm, mix) in enumerate(tool_mixes.items()):
        x = margin_l + plot_w / len(tool_mixes) * (i + 0.5) - bar_w / 2
        y_cursor = axis_y
        for j, tool in enumerate(names):
            count = mix.get(tool, 0)
            if not count:
                continue
            seg_h = plot_h * (count / vmax)
            y_cursor -= seg_h
            parts.append(
                f'<rect x="{x:.1f}" y="{y_cursor:.1f}" width="{bar_w:.1f}" height="{seg_h:.1f}" fill="{palette[j % len(palette)]}"/>'
            )
        parts.append(
            f'<text x="{x + bar_w / 2:.1f}" y="{y_cursor - 6:.1f}" font-family="sans-serif" font-size="13" fill="#1f2328" text-anchor="middle">{totals[arm]}</text>'
        )
        parts.append(
            f'<text x="{x + bar_w / 2:.1f}" y="{axis_y + 18:.1f}" font-family="sans-serif" font-size="12" fill="#57606a" text-anchor="middle">{ARM_LABELS.get(arm, arm)}</text>'
        )
    lx = margin_l
    for j, tool in enumerate(names):
        parts.append(
            f'<text x="{lx}" y="{height - 10}" font-family="sans-serif" font-size="11" fill="#1f2328">'
            f'<tspan fill="{palette[j % len(palette)]}">&#9632;</tspan> {tool}</text>'
        )
        lx += 8 * len(tool) + 40
        if lx > width - 100:
            break
    parts.append("</svg>")
    path.write_text("\n".join(parts) + "\n")


def build_scenario_dir(out_dir: Path, scenario_id: str, summaries: dict[str, dict]) -> None:
    headline = arm_table_rows(summaries)
    validity = sum(s["runs_with_zero_serena_calls"] for arm, s in summaries.items() if arm in ("serena", "serena_only"))
    (out_dir / "summary.md").write_text("\n".join(headline) + "\n")

    tool_mixes = {arm: summaries[arm]["tool_mix"] for arm in ARM_ITER_ORDER if arm in summaries}
    svg_bar_chart(
        out_dir / "wall-time.svg",
        "Wall time per completed task (s)",
        {arm: summaries[arm]["wall_sec_median"] for arm in summaries},
        ARM_COLORS,
    )
    svg_bar_chart(
        out_dir / "tokens.svg",
        "Total tokens (median)",
        {arm: summaries[arm]["total_tokens_median"] for arm in summaries},
        ARM_COLORS,
        value_fmt=lambda v: f"{v:,.0f}",
    )
    svg_tool_mix(out_dir / "tool-mix.svg", tool_mixes)

    tool_lines = []
    for arm in ARM_ITER_ORDER:
        if arm not in summaries:
            continue
        mix = summaries[arm]["tool_mix"]
        top = ", ".join(f"`{name}` ×{count}" for name, count in list(mix.items())[:10])
        tool_lines.append(f"- **{ARM_LABELS[arm]}**: {top or 'no tool calls recorded'}")
    index = [
        f"# Benchmark: {scenario_id}",
        "",
        "pi agent builds a Bloodshot title-card film with the DeepSeek V4.1 Flash model,",
        "across three arms: plain file tools (baseline), the Serena symbol tools added (serena),",
        "and the Serena symbol tools replacing read (serena-only).",
        "Gates: `./scripts/bloodshot verify bench_title` reports CLEAN and the f30 still renders at 1920×1080.",
        "",
        *headline,
        "",
        f"Serena-arm runs with zero Serena tool calls: {validity}.",
        "",
        "## Tool mix",
        "",
        *tool_lines,
        "",
        (
            f"Timed out runs: {sum(s['timed_out'] for s in summaries.values())}. "
            f"Tool errors: {sum(s['tool_errors'] for s in summaries.values())}."
        ),
        "",
        f"**{CAVEAT}**",
        "",
        "Charts: [wall time](wall-time.svg) · [tokens](tokens.svg) · [tool mix](tool-mix.svg) · [raw results](results.json)",
        "",
        (
            "Exact commands: `pi --mode json --model openrouter/deepseek/deepseek-v4.1-flash --thinking medium "
            "-ne -e builtin:mcp --skill <workspace>/skills/bloodshot -np --no-themes --tools <tools> --session-dir <run>/sessions -a "
            "[--no-mcp] -- <task>`; scenario in `bench/scenarios/bloodshot-title-card.json`, runner in `bench/run.py`."
        ),
        "",
    ]
    (out_dir / "index.md").write_text("\n".join(index))


def main() -> int:
    parser = argparse.ArgumentParser(description="benchmark report generator")
    parser.add_argument("--runs", default="bench/runs")
    parser.add_argument("--out", default="docs/bench")
    parser.add_argument("--scenario", default=None, help="only include this scenario id")
    args = parser.parse_args()
    runs_root = Path(args.runs) if os.path.isabs(args.runs) else REPO_ROOT / args.runs
    out_dir = Path(args.out) if os.path.isabs(args.out) else REPO_ROOT / args.out

    out_dir.mkdir(parents=True, exist_ok=True)
    if not runs_root.exists():
        print(f"error: runs directory not found: {runs_root}", file=sys.stderr)
        return 1

    by_scenario = collect(runs_root)
    scenarios = {s: arms for s, arms in by_scenario.items() if args.scenario is None or s == args.scenario}
    if not scenarios:
        print("error: no runs found", file=sys.stderr)
        return 1

    report: dict = {}
    for scenario_id, arms in sorted(scenarios.items()):
        summaries = {arm: summarize(results) for arm, results in sorted(arms.items())}
        report[scenario_id] = summaries
        build_scenario_dir(out_dir, scenario_id, summaries)

    (out_dir / "results.json").write_text(json.dumps(report, indent=2, sort_keys=True) + "\n")
    print(f"wrote {out_dir}/{{results.json,index.md,summary.md,wall-time.svg,tokens.svg,tool-mix.svg}}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
