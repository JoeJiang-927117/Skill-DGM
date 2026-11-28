"""Pluggable AgentRunner protocol + MockRunner for zero-API local evolution tests."""

from __future__ import annotations

import time
from abc import ABC, abstractmethod
from pathlib import Path

from skill_dgm.models import (
    ObservabilityLevel,
    RunMetrics,
    ScriptInvocation,
    SkillUsage,
    TaskSpec,
    Trajectory,
    TrajectoryStep,
)
from skill_dgm.sandbox import run_isolated, runner_network


class AgentRunner(ABC):
    """Abstract adapter interface that translates any coding agent into Trajectory v3."""

    reports_request_cost = False
    adapter_name: str = "base"
    model_name: str = "unknown"
    observability_level: ObservabilityLevel = ObservabilityLevel.L3_FULL

    @abstractmethod
    def run_task(
        self,
        *,
        skill_dir: Path | None,
        skill_sha256: str,
        task: TaskSpec,
        workspace_dir: Path,
        timeout_sec: int = 120,
    ) -> Trajectory:
        """Execute one task in an isolated workspace with an optional read-only Skill."""


class MockRunner(AgentRunner):
    """Deterministic local runner for testing & demonstrating the full Skill-DGM loop.

    Behavior:
    - If no skill is mounted (No-Skill Baseline): performs a naive copy/pass that leaves
      BOM, dirty dates, and NULL strings unfixed.
    - If a skill has `scripts/normalize_csv.py` AND `SKILL.md` instructs calling it:
      actually executes that script in the sandbox via Python subprocess!
    - Otherwise reads `SKILL.md` and applies only instructions explicitly present in it,
      producing realistic partial progress and informative error traces.
    """

    adapter_name = "mock"
    model_name = "mock-deterministic-v1"
    observability_level = ObservabilityLevel.L3_FULL

    def run_task(
        self,
        *,
        skill_dir: Path | None,
        skill_sha256: str,
        task: TaskSpec,
        workspace_dir: Path,
        timeout_sec: int = 120,
    ) -> Trajectory:
        t0 = time.perf_counter()
        steps: list[TrajectoryStep] = []
        usage = SkillUsage(source="runner_trace")
        seq = 0
        raw_csv = workspace_dir / "raw.csv"
        clean_csv = workspace_dir / "clean.csv"

        skill_text = ""
        if skill_dir is not None and (skill_dir / "SKILL.md").is_file():
            skill_text = (skill_dir / "SKILL.md").read_text(encoding="utf-8")
            usage.skill_md_read = True
            seq += 1
            steps.append(
                TrajectoryStep(
                    seq=seq,
                    kind="tool_call",
                    tool_category="read",
                    raw_tool_name="read_file",
                    args={"path": "SKILL.md"},
                )
            )
            seq += 1
            steps.append(
                TrajectoryStep(
                    seq=seq,
                    kind="tool_result",
                    call_seq=seq - 1,
                    output_preview=f"Loaded SKILL.md ({len(skill_text.splitlines())} lines)",
                )
            )

        # Prefer executing deterministic skill script if referenced & present
        csv_script = (skill_dir / "scripts" / "normalize_csv.py") if skill_dir else None
        json_script = (skill_dir / "scripts" / "migrate_config.py") if skill_dir else None
        config_v1 = workspace_dir / "config_v1.json"
        config_v2 = workspace_dir / "config_v2.json"

        if (
            json_script is not None
            and json_script.is_file()
            and "migrate_config.py" in skill_text
            and config_v1.is_file()
        ):
            seq += 1
            cmd = ["python", "/skill/scripts/migrate_config.py", config_v1.name, config_v2.name]
            steps.append(
                TrajectoryStep(
                    seq=seq,
                    kind="tool_call",
                    tool_category="bash",
                    raw_tool_name="bash",
                    args={"command": "python scripts/migrate_config.py config_v1.json config_v2.json"},
                )
            )
            proc = run_isolated(
                cmd, workspace=workspace_dir, skill=skill_dir, network=runner_network.get(),
                timeout=timeout_sec,
            )
            usage.scripts_executed.append(
                ScriptInvocation(path="scripts/migrate_config.py", exit_code=proc.returncode, count=1)
            )
            seq += 1
            steps.append(
                TrajectoryStep(
                    seq=seq,
                    kind="tool_result",
                    call_seq=seq - 1,
                    is_error=proc.returncode != 0,
                    exit_code=proc.returncode,
                    output_preview=(proc.stdout + proc.stderr).strip()[:400],
                )
            )
            final_msg = (
                "Executed scripts/migrate_config.py successfully."
                if proc.returncode == 0
                else f"Script failed with exit code {proc.returncode}: {proc.stderr.strip()}"
            )
        elif (
            csv_script is not None
            and csv_script.is_file()
            and "normalize_csv.py" in skill_text
            and raw_csv.is_file()
        ):
            seq += 1
            cmd = ["python", "/skill/scripts/normalize_csv.py", raw_csv.name, clean_csv.name]
            steps.append(
                TrajectoryStep(
                    seq=seq,
                    kind="tool_call",
                    tool_category="bash",
                    raw_tool_name="bash",
                    args={"command": f"python scripts/normalize_csv.py raw.csv clean.csv"},
                )
            )
            proc = run_isolated(
                cmd, workspace=workspace_dir, skill=skill_dir, network=runner_network.get(),
                timeout=timeout_sec,
            )
            usage.scripts_executed.append(
                ScriptInvocation(path="scripts/normalize_csv.py", exit_code=proc.returncode, count=1)
            )
            seq += 1
            steps.append(
                TrajectoryStep(
                    seq=seq,
                    kind="tool_result",
                    call_seq=seq - 1,
                    is_error=proc.returncode != 0,
                    exit_code=proc.returncode,
                    output_preview=(proc.stdout + proc.stderr).strip()[:400],
                )
            )
            final_msg = (
                "Executed scripts/normalize_csv.py successfully."
                if proc.returncode == 0
                else f"Script failed with exit code {proc.returncode}: {proc.stderr.strip()}"
            )
        elif raw_csv.is_file():
            # Fallback: ad-hoc LLM attempt without deterministic script
            seq += 1
            steps.append(
                TrajectoryStep(
                    seq=seq,
                    kind="tool_call",
                    tool_category="bash",
                    raw_tool_name="bash",
                    args={"command": "ad-hoc python inline csv transform"},
                )
            )
            raw_bytes = raw_csv.read_bytes()
            # Decode UTF-8 (strips BOM only if SKILL.md explicitly mentions utf-8-sig / BOM)
            if "utf-8-sig" in skill_text.lower() or "bom" in skill_text.lower():
                text = raw_bytes.decode("utf-8-sig", errors="replace")
            else:
                text = raw_bytes.decode("utf-8", errors="replace")

            # Naive NULL handling only if explicitly mentioned
            if "null" in skill_text.lower() and "empty" in skill_text.lower():
                text = text.replace(",NULL", ",").replace(",NaN", ",")

            # Ad-hoc agent forgets slash date padding (e.g. 2024/3/5 -> 2024-03-05) without a script
            clean_csv.write_text(text, encoding="utf-8")
            seq += 1
            steps.append(
                TrajectoryStep(
                    seq=seq,
                    kind="tool_result",
                    call_seq=seq - 1,
                    is_error=False,
                    exit_code=0,
                    output_preview="Wrote clean.csv via ad-hoc inline transform.",
                )
            )
            final_msg = "Completed ad-hoc CSV cleanup into clean.csv."
        else:
            final_msg = "No raw.csv found in workspace."

        seq += 1
        steps.append(TrajectoryStep(seq=seq, kind="llm_turn", content=final_msg))

        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        # Simulated token footprint proportional to SKILL.md size
        input_tokens = 800 + len(skill_text) // 4
        output_tokens = 250
        cost_usd = round((input_tokens * 3e-6) + (output_tokens * 15e-6), 6)

        return Trajectory(
            trajectory_id=f"traj_{skill_sha256[:8]}_{task.id}",
            skill_sha256=skill_sha256,
            task_id=task.id,
            runner_adapter=self.adapter_name,
            model=self.model_name,
            observability_level=self.observability_level,
            status="completed",
            metrics=RunMetrics(
                duration_ms=elapsed_ms,
                turns=max(1, len(steps) // 2),
                input_tokens=input_tokens,
                output_tokens=output_tokens,
                cost_usd=cost_usd,
            ),
            skill_usage=usage,
            steps=steps,
        )
