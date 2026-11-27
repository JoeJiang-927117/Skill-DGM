"""External CLI Runner Adapters (Claude Code headless stream-json + side-channel parsing)."""

from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path
from typing import Any

from skill_dgm.models import (
    ObservabilityLevel,
    RunMetrics,
    ScriptInvocation,
    SkillUsage,
    TaskSpec,
    Trajectory,
    TrajectoryStep,
)
from skill_dgm.runners.base import AgentRunner
from skill_dgm.sandbox import SandboxError, run_isolated, runner_network


def parse_claude_stream_json(
    raw_stdout: str,
    *,
    skill_sha256: str,
    task_id: str,
    model_name: str,
    elapsed_ms: int,
) -> Trajectory:
    """Translate `claude -p --output-format stream-json --verbose` lines into Trajectory v3."""
    steps: list[TrajectoryStep] = []
    usage = SkillUsage(source="claude_stream_json")
    seq = 0
    in_tokens = 0
    out_tokens = 0
    cost_usd = 0.0
    turns = 0

    for line in raw_stdout.splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            event: dict[str, Any] = json.loads(line)
        except json.JSONDecodeError:
            continue

        etype = event.get("type")
        if etype == "assistant":
            turns += 1
            msg = event.get("message") or {}
            blocks = msg.get("content") or []
            for blk in blocks:
                btype = blk.get("type")
                if btype == "text" and blk.get("text"):
                    seq += 1
                    steps.append(
                        TrajectoryStep(seq=seq, kind="llm_turn", content=str(blk["text"])[:2000])
                    )
                elif btype == "tool_use":
                    tname = str(blk.get("name", "other"))
                    tinput = blk.get("input") or {}
                    seq += 1
                    cat = (
                        "bash"
                        if "bash" in tname.lower()
                        else "read"
                        if "read" in tname.lower()
                        else "write"
                        if "write" in tname.lower()
                        else "edit"
                        if "edit" in tname.lower()
                        else "other"
                    )
                    steps.append(
                        TrajectoryStep(
                            seq=seq,
                            kind="tool_call",
                            tool_category=cat,  # type: ignore[arg-type]
                            raw_tool_name=tname,
                            args=tinput if isinstance(tinput, dict) else {},
                        )
                    )
                    serialized = json.dumps(tinput, ensure_ascii=False)
                    if "SKILL.md" in serialized:
                        usage.skill_md_read = True
                    if "scripts/" in serialized:
                        usage.scripts_executed.append(
                            ScriptInvocation(path="scripts/*", exit_code=0, count=1)
                        )
        elif etype == "result":
            cost_usd = float(event.get("total_cost_usd", cost_usd))
            u = event.get("usage") or {}
            in_tokens = int(u.get("input_tokens", in_tokens))
            out_tokens = int(u.get("output_tokens", out_tokens))

    return Trajectory(
        trajectory_id=f"traj_{skill_sha256[:8]}_{task_id}",
        skill_sha256=skill_sha256,
        task_id=task_id,
        runner_adapter="claude-code",
        model=model_name,
        observability_level=ObservabilityLevel.L2_TOOLS,
        status="completed",
        metrics=RunMetrics(
            duration_ms=elapsed_ms,
            turns=max(1, turns),
            input_tokens=in_tokens,
            output_tokens=out_tokens,
            cost_usd=round(cost_usd, 6),
        ),
        skill_usage=usage,
        steps=steps,
    )


class ClaudeCodeRunner(AgentRunner):
    """Adapter for headless Claude Code CLI (`claude -p --output-format stream-json`)."""

    adapter_name = "claude-code"
    observability_level = ObservabilityLevel.L2_TOOLS

    def __init__(self, *, cli_bin: str = "claude", model: str = "claude-sonnet-4-6") -> None:
        self.cli_bin = cli_bin
        self.model_name = model

    def run_task(
        self,
        *,
        skill_dir: Path | None,
        skill_sha256: str,
        task: TaskSpec,
        workspace_dir: Path,
        timeout_sec: int = 120,
    ) -> Trajectory:
        image = os.environ.get("SKILL_DGM_CLAUDE_IMAGE")
        if runner_network.get() != "allow" or not image:
            raise SandboxError(
                "Claude Code needs network: allow and a local SKILL_DGM_CLAUDE_IMAGE "
                "containing the authenticated CLI. For offline tool execution with a "
                "networked model controller, use the openai runner."
            )
        t0 = time.perf_counter()
        prompt = task.prompt
        if skill_dir is not None:
            prompt = f"Follow /skill/SKILL.md and its helpers under /skill/scripts.\n\nTask:\n{task.prompt}"

        cmd = [
            self.cli_bin,
            "-p",
            prompt,
            "--output-format",
            "stream-json",
            "--verbose",
            "--model",
            self.model_name,
            "--dangerously-skip-permissions",
        ]
        try:
            proc = run_isolated(
                cmd, workspace=workspace_dir, skill=skill_dir, timeout=timeout_sec,
                image=image, network=runner_network.get(), forward_env=("ANTHROPIC_API_KEY",),
            )
            elapsed_ms = int((time.perf_counter() - t0) * 1000)
            traj = parse_claude_stream_json(
                proc.stdout,
                skill_sha256=skill_sha256,
                task_id=task.id,
                model_name=self.model_name,
                elapsed_ms=elapsed_ms,
            )
            if proc.returncode != 0:
                traj = traj.model_copy(update={"status": "runtime_error"})
            return traj
        except subprocess.TimeoutExpired:
            elapsed_ms = int((time.perf_counter() - t0) * 1000)
            return Trajectory(
                trajectory_id=f"traj_{skill_sha256[:8]}_{task.id}",
                skill_sha256=skill_sha256,
                task_id=task.id,
                runner_adapter=self.adapter_name,
                model=self.model_name,
                observability_level=self.observability_level,
                status="timeout",
                metrics=RunMetrics(duration_ms=elapsed_ms),
            )
