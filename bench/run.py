#!/usr/bin/env python3
"""pi benchmark runner: measures pi agent runs against a scenario in a workspace.

Usage: python bench/run.py --scenario bench/scenarios/bloodshot-title-card.json \
           [--n N] [--arms baseline,serena] [--out bench/runs]

Writes one directory per run under <out>/<scenario_id>/<arm>-<i>/ containing
events.jsonl, stderr.log, sessions/, gate.log, and result.json.
"""

import argparse
import importlib.resources
import json
import os
import re
import shutil
import signal
import subprocess
import sys
import time
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parent.parent
PI = REPO_ROOT / ".tools" / "node_modules" / ".bin" / "pi"


def load_api_key() -> str | None:
    key = os.environ.get("OPENROUTER_API_KEY")
    if key:
        return key
    env_file = REPO_ROOT / ".env"
    if env_file.is_file():
        for line in env_file.read_text().splitlines():
            line = line.strip()
            if line.startswith("OPENROUTER_API_KEY="):
                return line.split("=", 1)[1].strip().strip("'\"")
    return None


def png_dimensions(path: Path) -> tuple[int, int] | None:
    try:
        with path.open("rb") as f:
            header = f.read(24)
        if header[:8] != b"\x89PNG\r\n\x1a\n" or header[12:16] != b"IHDR":
            return None
        return int.from_bytes(header[16:20], "big"), int.from_bytes(header[20:24], "big")
    except OSError:
        return None


def run_process(
    cmd: list[str] | str,
    cwd: Path,
    timeout: float,
    log_path: Path,
    shell: bool = False,
    stdout_path: Path | None = None,
    env: dict | None = None,
) -> tuple[int, float, bool]:
    """Run a process with a hard timeout; returns (rc, wall_sec, timed_out).

    stderr always goes to log_path. stdout goes to stdout_path when given,
    otherwise it is appended to log_path (used for shell gates).
    """
    start = time.perf_counter()
    timed_out = False
    with log_path.open("w") as log:
        proc = subprocess.Popen(
            cmd,
            cwd=str(cwd),
            shell=shell,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT if shell else log,
            stdin=subprocess.DEVNULL,
            start_new_session=True,
            text=True,
            env=env,
        )
        stdout = ""
        try:
            stdout, _ = proc.communicate(timeout=timeout)
        except subprocess.TimeoutExpired:
            timed_out = True
            os.killpg(os.getpgid(proc.pid), signal.SIGKILL)
            try:
                stdout, _ = proc.communicate(timeout=10)
            except subprocess.TimeoutExpired:
                proc.kill()
                proc.wait()
        if stdout_path is not None:
            stdout_path.write_text(stdout or "")
        elif shell:
            log.write(stdout or "")
    return proc.returncode, time.perf_counter() - start, timed_out


def parse_events(events_path: Path) -> dict:
    usage_keys = ("input", "output", "cacheRead", "cacheWrite", "totalTokens")
    usage: dict = {k: 0 for k in usage_keys}
    usage["cost_total"] = 0.0
    tool_calls: dict[str, int] = {}
    tool_errors = 0
    turns = 0
    peak_context_tokens = 0
    with events_path.open() as f:
        for line in f:
            line = line.strip()
            if not line:
                continue
            try:
                ev = json.loads(line)
            except json.JSONDecodeError:
                continue
            if ev.get("type") == "message_end" and ev.get("message", {}).get("role") == "assistant":
                turns += 1
                u = ev["message"].get("usage") or ev.get("usage") or {}
                for k in usage_keys:
                    usage[k] += int(u.get(k) or 0)
                usage["cost_total"] += float((u.get("cost") or {}).get("total") or 0.0)
                peak_context_tokens = max(peak_context_tokens, int(u.get("input") or 0) + int(u.get("cacheRead") or 0))
            elif ev.get("type") == "tool_execution_end":
                name = ev.get("toolName") or "unknown"
                tool_calls[name] = tool_calls.get(name, 0) + 1
                if ev.get("isError"):
                    tool_errors += 1
    serena_tool_calls = sum(count for name, count in tool_calls.items() if name.startswith("mcp__serena__"))
    return {
        "usage": usage,
        "tool_calls": tool_calls,
        "tool_errors": tool_errors,
        "turns": turns,
        "serena_tool_calls": serena_tool_calls,
        "peak_context_tokens": peak_context_tokens,
    }


def arm_order(round_index: int, arms: list[str]) -> list[str]:
    """Interleave arms: alternate which arm goes first each round."""
    offset = (round_index - 1) % len(arms)
    return arms[offset:] + arms[:offset]


def prepare_workspace(workspace: Path, arm: str, template_mcp: str, template_project: str) -> None:
    """Materialize the Serena project config in both arms; MCP config only for MCP arms."""
    project_dir = workspace / ".serena"
    project_dir.mkdir(exist_ok=True)
    (project_dir / "project.yml").write_text(template_project)
    mcp_path = workspace / ".pi" / "mcp.json"
    if arm["mcp"]:
        mcp_path.parent.mkdir(exist_ok=True)
        mcp_path.write_text(template_mcp)
    else:
        mcp_path.unlink(missing_ok=True)


def ensure_serena_home() -> Path:
    """Materialize an isolated Serena home under .work so runs do not depend on the user's
    global config; trust all project path patterns (the benchmark roots are throwaway copies)."""
    home = REPO_ROOT / ".work" / "serena-home"
    home.mkdir(parents=True, exist_ok=True)
    config_path = home / "serena_config.yml"
    if not config_path.exists():
        template = importlib.resources.files("serena") / "resources" / "serena_config.template.yml"
        text = template.read_text(encoding="utf-8")
        text = re.sub(r"(?m)^trusted_project_path_patterns:.*$", 'trusted_project_path_patterns: ["**"]', text)
        config_path.write_text(text, encoding="utf-8")
    return home


def main() -> int:
    parser = argparse.ArgumentParser(description="pi benchmark runner")
    parser.add_argument("--scenario", required=True)
    parser.add_argument("--n", type=int, default=None, help="override runs per arm")
    parser.add_argument("--arms", default=None, help="comma-separated arm subset, e.g. baseline,serena")
    parser.add_argument("--out", default="bench/runs")
    parser.add_argument("--fresh", action="store_true", help="delete existing results for this scenario first")
    args = parser.parse_args()

    if not PI.is_file():
        print(f"error: pi not found at {PI}; run scripts/env/setup.sh", file=sys.stderr)
        return 1
    api_key = load_api_key()
    if api_key is None:
        print("error: OPENROUTER_API_KEY is not set (export it or put it in .env)", file=sys.stderr)
        return 1

    scenario = json.loads(Path(args.scenario).read_text())
    n = args.n or scenario["n"]
    scenario_arms = scenario["arms"]
    arm_order_canonical = [a for a in ("baseline", "serena", "serena_only") if a in scenario_arms]
    arms = [a.strip() for a in args.arms.split(",")] if args.arms else arm_order_canonical
    for arm in arms:
        if arm not in scenario_arms:
            print(f"error: unknown arm {arm!r}; known: {list(scenario_arms)}", file=sys.stderr)
            return 2

    workspace = REPO_ROOT / scenario.get("workspace", ".work/Bloodshot")
    if not workspace.is_dir():
        print(f"error: workspace not found: {workspace}", file=sys.stderr)
        return 1
    if scenario.get("workspace_commit"):
        commit = subprocess.run(
            ["git", "-C", str(workspace), "rev-parse", "HEAD"], capture_output=True, text=True, check=True
        ).stdout.strip()
        if commit != scenario["workspace_commit"]:
            print(
                f"error: workspace commit {commit[:9]} != pinned {scenario['workspace_commit'][:9]}; "
                "re-run the Bloodshot setup step",
                file=sys.stderr,
            )
            return 1

    task_text = (REPO_ROOT / scenario["task_file"]).read_text()
    template_mcp = (REPO_ROOT / "bench/pi/serena.mcp.json").read_text()
    template_project = (REPO_ROOT / "bench/pi/project.yml").read_text()
    template_mcp = (
        template_mcp.replace("@REPO@", str(REPO_ROOT))
        .replace("@BLOODSHOT@", str(workspace))
        .replace("@CONTEXT@", "ide")
        .replace("@SERENA_HOME@", str(ensure_serena_home()))
    )
    template_project = template_project.replace("@EXCLUDED_TOOLS@\n", "").replace("@EXCLUDED_TOOLS@", "")

    out_root = REPO_ROOT / args.out / scenario["id"]
    if out_root.exists():
        if not args.fresh:
            print(
                f"error: results already exist in {out_root}; pass --fresh to delete them first",
                file=sys.stderr,
            )
            return 2
        shutil.rmtree(out_root)
    out_root.mkdir(parents=True, exist_ok=True)

    env = dict(os.environ)
    env["PATH"] = f"{REPO_ROOT / '.tools' / 'node_modules' / '.bin'}:{env.get('PATH', '')}"
    env["OPENROUTER_API_KEY"] = api_key

    for round_index in range(1, n + 1):
        for arm in arm_order(round_index, arms):
            arm_cfg = scenario_arms[arm]
            run_dir = out_root / f"{arm}-{round_index}"
            run_dir.mkdir(parents=True, exist_ok=True)
            print(f"=== {scenario['id']} round {round_index} arm {arm} -> {run_dir} ===", flush=True)

            argv = [
                str(PI),
                "--mode",
                "json",
                "--model",
                scenario["model"],
                "--thinking",
                scenario["thinking"],
                "-ne",
                "-e",
                "builtin:mcp",
                "--skill",
                str(workspace / scenario["skill"]),
                "-np",
                "--no-themes",
                "--tools",
                arm_cfg["tools"],
                "--session-dir",
                str(run_dir / "sessions"),
                "-a",
            ]
            if arm_cfg.get("append_system_prompt"):
                argv += ["--append-system-prompt", arm_cfg["append_system_prompt"]]
            task_for_run = task_text
            if arm_cfg["mcp"] and arm_cfg.get("append_system_prompt"):
                # escalate: repeat the nudge inside the task text so the model cannot miss the tools
                task_for_run = arm_cfg["append_system_prompt"] + "\n\n" + task_text
            argv += ["--", task_for_run]
            if not arm_cfg["mcp"]:
                argv.insert(-2, "--no-mcp")

            exit_code, wall_sec, timed_out = run_process(
                argv,
                cwd=workspace,
                timeout=scenario["timeout_sec"],
                log_path=run_dir / "stderr.log",
                stdout_path=run_dir / "events.jsonl",
                env=env,
            )
            stats = parse_events(run_dir / "events.jsonl")

            gate_results = []
            for gate_cmd in scenario["gate"]:
                rc, _sec, gate_timed_out = run_process(
                    gate_cmd,
                    cwd=workspace,
                    timeout=scenario["gate_timeout_sec"],
                    log_path=run_dir / "gate.log",
                    shell=True,
                )
                gate_results.append({"cmd": gate_cmd, "rc": 124 if gate_timed_out else rc})

            artifacts_ok = True
            for artifact in scenario.get("artifacts", []):
                p = workspace / artifact
                if not p.is_file():
                    artifacts_ok = False
                    print(f"  artifact missing: {artifact}", file=sys.stderr)
                elif artifact.endswith(".png"):
                    dims = png_dimensions(p)
                    if dims != (1920, 1080):
                        artifacts_ok = False
                        print(f"  artifact {artifact}: bad dimensions {dims}", file=sys.stderr)

            success = not timed_out and exit_code == 0 and all(g["rc"] == 0 for g in gate_results) and artifacts_ok
            result = {
                "scenario": scenario["id"],
                "arm": arm,
                "i": round_index,
                "wall_sec": round(wall_sec, 3),
                "exit_code": exit_code,
                "timed_out": timed_out,
                "gate": gate_results,
                "success": success,
                **stats,
            }
            (run_dir / "result.json").write_text(json.dumps(result, indent=2))
            print(
                f"  success={success} wall={wall_sec:.1f}s turns={stats['turns']} "
                f"tokens={stats['usage']['totalTokens']} cost=${stats['usage']['cost_total']:.4f} "
                f"serena_calls={stats['serena_tool_calls']} peak_ctx={stats['peak_context_tokens']}",
                flush=True,
            )

    return 0


if __name__ == "__main__":
    sys.exit(main())
