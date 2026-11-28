"""Real LLM-driven atomic Skill Mutator (OpenAI-compatible API, zero SDK dependency)."""

from __future__ import annotations

import json
import os
import re
from pathlib import Path
from typing import Any, Literal

from skill_dgm.costs import check_budget, record_cost
from skill_dgm.evolver.engine import MutationProposal, Mutator
from skill_dgm.models import (
    FailureDigest,
    MutationDiagnosis,
    MutationOperator,
    SkillSnapshot,
)
from skill_dgm.runners.openai_compat import post_chat_completion
from skill_dgm.skill.package import iter_skill_files

JSON_FENCE_RE = re.compile(r"```(?:json)?\s*(\{.*?\})\s*```", re.DOTALL)

SYSTEM_PROMPT = """You are the Evolver inside Skill-DGM (Darwin Gödel Machine for Agent Skills).
Given a parent standard Agent Skill (`SKILL.md` + optional `scripts/`/`references/`), compact `FailureDigest` evidence, and `negative_lessons` from previously rejected mutations, propose ONE ATOMIC, HIGH-LEVERAGE mutation.

Rules:
1. Prefer `SCRIPTIFY` (extract deterministic Python script under `scripts/` + unittest under `scripts/tests/`) when the agent repeatedly fails deterministic parsing/validation/formatting steps.
2. Keep `SKILL.md` concise; never bloat with redundant prose.
3. Never hardcode specific test filenames, test inputs, or user-specific absolute paths.
4. Respect `negative_lessons` — do NOT repeat already-rejected dead ends.
5. Output ONLY a single valid JSON object matching this exact schema:
{
  "operator": "PATCH_DOC" | "PATCH_SCRIPT" | "SCRIPTIFY" | "ROUTE",
  "blast_radius": "description" | "single_section" | "single_script" | "multi_file",
  "root_cause": "concise root cause diagnosis",
  "hypothesis": "single atomic hypothesis for why this change improves lift",
  "file_updates": {
    "SKILL.md": "full updated file content...",
    "scripts/helper.py": "optional new/updated script..."
  }
}
"""


def _extract_json_object(text: str) -> dict[str, Any]:
    text = text.strip()
    m = JSON_FENCE_RE.search(text)
    if m:
        text = m.group(1)
    start = text.find("{")
    end = text.rfind("}")
    if start == -1 or end == -1 or end <= start:
        raise ValueError("LLM mutator response did not contain a JSON object.")
    return json.loads(text[start : end + 1])


def _safe_target_path(candidate_dir: Path, rel_path: str) -> Path:
    if Path(rel_path).is_absolute():
        raise ValueError(f"Absolute path forbidden in file_updates: {rel_path}")
    target = (candidate_dir / rel_path).resolve()
    root = candidate_dir.resolve()
    if target == root or root not in target.parents:
        raise ValueError(f"Path traversal forbidden in file_updates: {rel_path}")
    return target


class LLMMutator(Mutator):
    """Generates structured atomic Skill mutations using any OpenAI-compatible model."""

    reports_request_cost = True

    def __init__(
        self,
        *,
        base_url: str | None = None,
        api_key: str | None = None,
        model: str | None = None,
        evolver_skill_sha: str = "llm_mutator_v1",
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
        self.model = (
            model
            or os.environ.get("SKILL_DGM_MUTATOR_MODEL")
            or os.environ.get("SKILL_DGM_MODEL")
            or os.environ.get("OPENAI_MODEL")
            or "gpt-4o-mini"
        )
        self.evolver_skill_sha = evolver_skill_sha
        self.input_cost_per_1m = input_cost_per_1m
        self.output_cost_per_1m = output_cost_per_1m

    def _build_user_prompt(
        self,
        parent_dir: Path,
        parent_snapshot: SkillSnapshot,
        digests: list[FailureDigest],
        negative_lessons: list[str],
    ) -> str:
        files_bundle: dict[str, str] = {}
        for rel in iter_skill_files(parent_dir):
            content = (parent_dir / rel).read_text(encoding="utf-8", errors="replace")
            files_bundle[rel.as_posix()] = content[:8000]

        payload = {
            "parent_snapshot": {
                "name": parent_snapshot.name,
                "sha256": parent_snapshot.sha256[:12],
                "stats": parent_snapshot.stats.model_dump(),
            },
            "current_files": files_bundle,
            "failure_digests": [d.model_dump(mode="json") for d in digests[:5]],
            "negative_lessons_to_avoid": negative_lessons[:5],
        }
        return json.dumps(payload, indent=2, ensure_ascii=False)

    def propose(
        self,
        *,
        parent_dir: Path,
        candidate_dir: Path,
        parent_snapshot: SkillSnapshot,
        digests: list[FailureDigest],
        negative_lessons: list[str],
    ) -> MutationProposal | None:
        if not digests:
            return None

        user_prompt = self._build_user_prompt(
            parent_dir, parent_snapshot, digests, negative_lessons
        )
        check_budget()
        resp = post_chat_completion(
            base_url=self.base_url,
            api_key=self.api_key,
            payload={
                "model": self.model,
                "messages": [
                    {"role": "system", "content": SYSTEM_PROMPT},
                    {"role": "user", "content": user_prompt},
                ],
                "temperature": 0.3,
            },
            timeout_sec=120,
        )

        usage = resp.get("usage") or {}
        in_tok = int(usage.get("prompt_tokens", 0))
        out_tok = int(usage.get("completion_tokens", 0))
        cost = round(
            (in_tok / 1_000_000) * self.input_cost_per_1m
            + (out_tok / 1_000_000) * self.output_cost_per_1m,
            6,
        )

        record_cost("mutator", cost)
        raw_content = str(((resp.get("choices") or [{}])[0].get("message") or {}).get("content", ""))
        plan = _extract_json_object(raw_content)

        updates = plan.get("file_updates")
        if not isinstance(updates, dict) or not updates:
            return None

        for rel_path, content in updates.items():
            target = _safe_target_path(candidate_dir, str(rel_path))
            target.parent.mkdir(parents=True, exist_ok=True)
            target.write_text(str(content), encoding="utf-8")

        op_str = str(plan.get("operator", "PATCH_DOC"))
        try:
            operator = MutationOperator(op_str)
        except ValueError:
            operator = MutationOperator.PATCH_DOC

        raw_radius = str(plan.get("blast_radius", "single_section"))
        valid_radii = {"description", "single_section", "single_script", "multi_file"}
        blast_radius: Literal["description", "single_section", "single_script", "multi_file"] = (
            raw_radius if raw_radius in valid_radii else "single_section"  # type: ignore[assignment]
        )

        return MutationProposal(
            operator=operator,
            blast_radius=blast_radius,
            diagnosis=MutationDiagnosis(
                target_tasks=[d.task_id for d in digests],
                root_cause=str(plan.get("root_cause", "Diagnosed from failure digests."))[:300],
                hypothesis=str(plan.get("hypothesis", "Apply LLM-proposed atomic skill update."))[:300],
            ),
            evolver_skill_sha=self.evolver_skill_sha,
            mutation_cost_usd=cost,
        )
