"""OpenAI-compatible multi-turn AgentRunner (OpenAI / DeepSeek / Qwen / Ollama / OpenRouter).

Uses only Python stdlib HTTP (`urllib.request`) so it works out of the box with zero extra
SDK installation while providing full L3_FULL observability, sandbox workspace jailing,
and automatic `skill_usage` tracking.
"""

from __future__ import annotations

import json
import os
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from skill_dgm.costs import check_budget, record_cost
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

TOOL_SCHEMAS: list[dict[str, Any]] = [
    {
        "type": "function",
        "function": {
            "name": "list_files",
            "description": "List files inside the workspace or skill directory.",
            "parameters": {
                "type": "object",
                "properties": {
                    "root": {
                        "type": "string",
                        "enum": ["workspace", "skill"],
                        "default": "workspace",
                    }
                },
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "read_file",
            "description": "Read a UTF-8 text file from workspace or mounted read-only skill directory.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "root": {
                        "type": "string",
                        "enum": ["workspace", "skill"],
                        "default": "workspace",
                    },
                },
                "required": ["path"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "write_file",
            "description": "Write UTF-8 text to a relative path inside the workspace.",
            "parameters": {
                "type": "object",
                "properties": {
                    "path": {"type": "string"},
                    "content": {"type": "string"},
                },
                "required": ["path", "content"],
            },
        },
    },
    {
        "type": "function",
        "function": {
            "name": "run_bash",
            "description": (
                "Run a shell command in the workspace directory. Use $SKILL_DIR to reference "
                "read-only skill scripts (e.g., python $SKILL_DIR/scripts/foo.py)."
            ),
            "parameters": {
                "type": "object",
                "properties": {
                    "command": {"type": "string"},
                },
                "required": ["command"],
            },
        },
    },
]


def post_chat_completion(
    *,
    base_url: str,
    api_key: str,
    payload: dict[str, Any],
    timeout_sec: int = 120,
) -> dict[str, Any]:
    """Call any OpenAI-compatible `/chat/completions` endpoint via stdlib urllib."""
    endpoint = base_url.rstrip("/")
    if not endpoint.endswith("/chat/completions"):
        endpoint = f"{endpoint}/chat/completions"

    body = json.dumps(payload, ensure_ascii=False).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    if api_key:
        headers["Authorization"] = f"Bearer {api_key}"

    req = urllib.request.Request(endpoint, data=body, headers=headers, method="POST")
    try:
        with urllib.request.urlopen(req, timeout=timeout_sec) as resp:
            return json.loads(resp.read().decode("utf-8"))
    except urllib.error.HTTPError as exc:
        err_body = exc.read().decode("utf-8", errors="replace")[:500]
        raise RuntimeError(f"LLM API HTTP {exc.code}: {err_body}") from exc


def _resolve_jailed(root_dir: Path, rel_path: str) -> Path:
    candidate = (root_dir / rel_path).resolve()
    root_resolved = root_dir.resolve()
    if candidate != root_resolved and root_resolved not in candidate.parents:
        raise ValueError(f"Path escapes sandbox root: {rel_path}")
    return candidate


class OpenAICompatibleRunner(AgentRunner):
    """Real multi-turn tool-using coding agent backed by any OpenAI-compatible API."""

    reports_request_cost = True
    adapter_name = "openai"
    observability_level = ObservabilityLevel.L3_FULL

    def __init__(
        self,
        *,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        max_turns: int = 12,
        input_cost_per_1m: float = 0.5,
        output_cost_per_1m: float = 1.5,
    ) -> None:
        self.base_url = (
            base_url
            or os.environ.get("SKILL_DGM_BASE_URL")
            or os.environ.get("OPENAI_BASE_URL")
            or "https://api.openai.com/v1"
        )
        self.api_key = (
            api_key
            or os.environ.get("SKILL_DGM_API_KEY")
            or os.environ.get("OPENAI_API_KEY")
            or ""
        )
        self.model_name = (
            model
            or os.environ.get("SKILL_DGM_MODEL")
            or os.environ.get("OPENAI_MODEL")
            or "gpt-4o-mini"
        )
        self.max_turns = max_turns
        self.input_cost_per_1m = input_cost_per_1m
        self.output_cost_per_1m = output_cost_per_1m

    def _exec_tool(
        self,
        *,
        name: str,
        args: dict[str, Any],
        workspace_dir: Path,
        skill_dir: Path | None,
        usage: SkillUsage,
        script_counts: dict[str, ScriptInvocation],
        timeout_sec: int,
    ) -> tuple[str, bool, int | None]:
        try:
            if name == "list_files":
                root_key = args.get("root", "workspace")
                base = skill_dir if (root_key == "skill" and skill_dir) else workspace_dir
                files = sorted(
                    p.relative_to(base).as_posix() for p in base.rglob("*") if p.is_file()
                )
                return "\n".join(files) or "(empty)", False, 0

            if name == "read_file":
                root_key = args.get("root", "workspace")
                rel = str(args["path"])
                if root_key == "skill":
                    if skill_dir is None:
                        return "Error: no skill mounted.", True, 1
                    target = _resolve_jailed(skill_dir, rel)
                    norm = target.relative_to(skill_dir.resolve()).as_posix()
                    if norm == "SKILL.md":
                        usage.skill_md_read = True
                    elif norm.startswith("references/") and norm not in usage.references_read:
                        usage.references_read.append(norm)
                else:
                    target = _resolve_jailed(workspace_dir, rel)
                if not target.is_file():
                    return f"Error: file not found: {rel}", True, 1
                return target.read_text(encoding="utf-8", errors="replace")[:16000], False, 0

            if name == "write_file":
                rel = str(args["path"])
                target = _resolve_jailed(workspace_dir, rel)
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(str(args["content"]), encoding="utf-8")
                return f"Wrote {len(str(args['content']))} chars to {rel}", False, 0

            if name == "run_bash":
                cmd = str(args["command"])
                if skill_dir is not None:
                    # Detect script executions inside $SKILL_DIR/scripts/
                    for script_p in (
                        skill_dir.rglob("*") if (skill_dir / "scripts").is_dir() else []
                    ):
                        if script_p.is_file():
                            rel_s = script_p.relative_to(skill_dir).as_posix()
                            if rel_s.startswith("scripts/") and (
                                rel_s in cmd or script_p.name in cmd
                            ):
                                inv = script_counts.get(rel_s)
                                if inv is None:
                                    inv = ScriptInvocation(path=rel_s, exit_code=0, count=0)
                                    script_counts[rel_s] = inv
                                inv.count += 1

                proc = run_isolated(
                    ["sh", "-c", cmd], workspace=workspace_dir, skill=skill_dir,
                    network=runner_network.get(),
                    timeout=min(timeout_sec, 60),
                )
                if skill_dir is not None:
                    for rel_s, inv in script_counts.items():
                        if rel_s in cmd or Path(rel_s).name in cmd:
                            inv.exit_code = proc.returncode
                combined = (proc.stdout + ("\n" + proc.stderr if proc.stderr else "")).strip()
                return combined[:4000] or f"(exit {proc.returncode})", proc.returncode != 0, proc.returncode

            return f"Error: unknown tool '{name}'", True, 1
        except SandboxError:
            raise
        except Exception as exc:
            return f"Tool error: {exc}", True, 1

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
        usage = SkillUsage(source="runner_trace")
        script_counts: dict[str, ScriptInvocation] = {}
        steps: list[TrajectoryStep] = []
        seq = 0
        in_tokens = 0
        out_tokens = 0
        status: Any = "completed"

        system_lines = [
            "You are a precise coding agent solving a task inside an isolated workspace.",
            "Use the provided tools (`list_files`, `read_file`, `write_file`, `run_bash`) to inspect files and produce the requested outputs.",
        ]
        if skill_dir is not None and (skill_dir / "SKILL.md").is_file():
            skill_text = (skill_dir / "SKILL.md").read_text(encoding="utf-8")
            usage.skill_md_read = True
            system_lines.append(
                "\nYou have the following mounted Skill (read-only at `$SKILL_DIR`). Follow it carefully:\n"
                + skill_text
            )

        messages: list[dict[str, Any]] = [
            {"role": "system", "content": "\n".join(system_lines)},
            {"role": "user", "content": task.prompt},
        ]

        tool_cat_map = {
            "list_files": "search",
            "read_file": "read",
            "write_file": "write",
            "run_bash": "bash",
        }

        turns = 0
        for turn in range(1, self.max_turns + 1):
            if (time.perf_counter() - t0) > timeout_sec:
                status = "timeout"
                break
            turns = turn
            check_budget()
            try:
                resp = post_chat_completion(
                    base_url=self.base_url,
                    api_key=self.api_key,
                    payload={
                        "model": self.model_name,
                        "messages": messages,
                        "tools": TOOL_SCHEMAS,
                        "temperature": 0.2,
                    },
                    timeout_sec=max(10, int(timeout_sec - (time.perf_counter() - t0))),
                )
            except Exception as exc:
                status = "runtime_error"
                seq += 1
                steps.append(
                    TrajectoryStep(
                        seq=seq, kind="system_event", is_error=True, content=str(exc)[:500]
                    )
                )
                break

            tok = resp.get("usage") or {}
            prompt_tokens = int(tok.get("prompt_tokens", 0))
            completion_tokens = int(tok.get("completion_tokens", 0))
            in_tokens += prompt_tokens
            out_tokens += completion_tokens
            record_cost("runner", (prompt_tokens * self.input_cost_per_1m
                                   + completion_tokens * self.output_cost_per_1m) / 1_000_000)

            choice = (resp.get("choices") or [{}])[0]
            msg = choice.get("message") or {}
            content = msg.get("content") or ""
            tool_calls = msg.get("tool_calls") or []

            if content:
                seq += 1
                steps.append(TrajectoryStep(seq=seq, kind="llm_turn", content=str(content)[:2000]))

            messages.append(msg)
            if not tool_calls:
                break

            for tc in tool_calls:
                fn = tc.get("function") or {}
                t_name = str(fn.get("name", "other"))
                raw_args = fn.get("arguments", "{}")
                try:
                    parsed_args = json.loads(raw_args) if isinstance(raw_args, str) else dict(raw_args)
                except json.JSONDecodeError:
                    parsed_args = {}

                seq += 1
                call_seq = seq
                steps.append(
                    TrajectoryStep(
                        seq=seq,
                        kind="tool_call",
                        tool_category=tool_cat_map.get(t_name, "other"),  # type: ignore[arg-type]
                        raw_tool_name=t_name,
                        args=parsed_args,
                    )
                )
                out_text, is_err, exit_code = self._exec_tool(
                    name=t_name,
                    args=parsed_args,
                    workspace_dir=workspace_dir,
                    skill_dir=skill_dir,
                    usage=usage,
                    script_counts=script_counts,
                    timeout_sec=timeout_sec,
                )
                seq += 1
                steps.append(
                    TrajectoryStep(
                        seq=seq,
                        kind="tool_result",
                        call_seq=call_seq,
                        is_error=is_err,
                        exit_code=exit_code,
                        output_preview=out_text[:500],
                    )
                )
                messages.append(
                    {
                        "role": "tool",
                        "tool_call_id": tc.get("id", f"call_{call_seq}"),
                        "content": out_text,
                    }
                )
        else:
            status = "max_turns_exceeded"

        usage.scripts_executed = list(script_counts.values())
        elapsed_ms = int((time.perf_counter() - t0) * 1000)
        cost_usd = round(
            (in_tokens / 1_000_000) * self.input_cost_per_1m
            + (out_tokens / 1_000_000) * self.output_cost_per_1m,
            6,
        )

        return Trajectory(
            trajectory_id=f"traj_{skill_sha256[:8]}_{task.id}",
            skill_sha256=skill_sha256,
            task_id=task.id,
            runner_adapter=self.adapter_name,
            model=self.model_name,
            observability_level=self.observability_level,
            status=status,
            metrics=RunMetrics(
                duration_ms=elapsed_ms,
                turns=turns,
                input_tokens=in_tokens,
                output_tokens=out_tokens,
                cost_usd=cost_usd,
            ),
            skill_usage=usage,
            steps=steps,
        )
