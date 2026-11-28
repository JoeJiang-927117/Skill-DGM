"""Core v3 immutable primitives for Skill-DGM.

Four homoiconic primitives shared by both Target Skill evolution and Meta-Skill
self-referential evolution:
1. SkillSnapshot
2. TaskSpec / BenchConfig
3. EvalReceipt (with Trajectory & FailureDigest)
4. MutationEvent
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from enum import Enum
from pathlib import Path
from typing import Any, Literal

import yaml
from pydantic import BaseModel, ConfigDict, Field, field_validator


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat()


# ---------------------------------------------------------------------------
# Primitive 1: SkillSnapshot
# ---------------------------------------------------------------------------


class SkillRole(str, Enum):
    TARGET = "target"
    META_EVOLVER = "meta_evolver"


class SkillStats(BaseModel):
    model_config = ConfigDict(frozen=True)

    skill_md_lines: int = 0
    description_tokens_est: int = 0
    script_count: int = 0
    reference_count: int = 0
    total_files: int = 0


class SkillSnapshot(BaseModel):
    """Content-addressed immutable snapshot of a standard SKILL.md directory."""

    model_config = ConfigDict(frozen=True)

    sha256: str
    name: str
    description: str
    role: SkillRole = SkillRole.TARGET
    parent_shas: tuple[str, ...] = ()
    stats: SkillStats = Field(default_factory=SkillStats)
    created_at: str = Field(default_factory=utc_now_iso)


# ---------------------------------------------------------------------------
# Primitive 2: TaskSpec & BenchConfig (bench.yaml v3)
# ---------------------------------------------------------------------------


class CompanionSkill(BaseModel):
    name: str
    description: str
    difficulty: Literal["easy", "hard"] = "easy"


class SandboxConfig(BaseModel):
    network: Literal["none", "allow"] = "none"
    readonly_skill_dir: Literal[True] = True
    timeout_sec: int = 120
    max_turns: int = 15


class RuntimeConfig(BaseModel):
    sandbox: SandboxConfig = Field(default_factory=SandboxConfig)


class EcosystemConfig(BaseModel):
    max_skill_lines: int = 400
    max_description_tokens: int = 80
    companion_skills: list[CompanionSkill] = Field(default_factory=list)


class TrialsConfig(BaseModel):
    smoke: int = 1
    train: int = 1
    holdout: int = 1


class EvaluationConfig(BaseModel):
    run_no_skill_baseline: bool = True
    trials: TrialsConfig = Field(default_factory=TrialsConfig)
    variance_penalty: float = 0.5
    smoke_tags: list[str] = Field(default_factory=lambda: ["smoke"])
    promote_threshold: float = 0.4


class FunnelConfig(BaseModel):
    run_script_self_tests: bool = True
    cache_dir: str = ".skill-dgm/cache"
    ablate_every_n_champions: int = 2


class FitnessWeights(BaseModel):
    task_score: float = 0.85
    trigger_score: float = 0.15


class FitnessPenalties(BaseModel):
    line_overflow_penalty: float = 0.001
    token_penalty_per_10k: float = 0.01


class FitnessConfig(BaseModel):
    weights: FitnessWeights = Field(default_factory=FitnessWeights)
    penalties: FitnessPenalties = Field(default_factory=FitnessPenalties)


class FileCheck(BaseModel):
    path: str
    exists: bool = True
    encoding: str | None = None
    contains: list[str] = Field(default_factory=list)
    not_contains: list[str] = Field(default_factory=list)
    regex_match: str | None = None


class GraderSpec(BaseModel):
    type: Literal["command", "file_assert", "llm_judge"]
    weight: float = 1.0
    run: str | None = None
    checks: list[FileCheck] = Field(default_factory=list)
    rubric: list[str] = Field(default_factory=list)
    mode: Literal["rubric", "pairwise"] = "rubric"


class WorkspaceSpec(BaseModel):
    fixture_dir: str | None = None
    files: dict[str, str] = Field(default_factory=dict)
    setup_cmd: str | None = None


class TaskSpec(BaseModel):
    id: str
    split: Literal["train", "holdout"] = "train"
    provenance: Literal["human", "imported_trace", "synthesized", "meta_eval"] = "human"
    must_pass: bool = False
    weight: float = 1.0
    tags: list[str] = Field(default_factory=list)
    prompt: str
    workspace: WorkspaceSpec = Field(default_factory=WorkspaceSpec)
    graders: list[GraderSpec] = Field(default_factory=list)

    def content_hash(self) -> str:
        payload = json.dumps(self.model_dump(mode="json"), sort_keys=True, ensure_ascii=False)
        return hashlib.sha256(payload.encode("utf-8")).hexdigest()[:16]


class TriggerCase(BaseModel):
    id: str
    split: Literal["train", "holdout"] = "train"
    prompt: str
    expected: Literal["trigger", "ignore"]


class TriggerConfig(BaseModel):
    cases: list[TriggerCase] = Field(default_factory=list)


class BenchConfig(BaseModel):
    version: str = "3"
    name: str
    runtime: RuntimeConfig = Field(default_factory=RuntimeConfig)
    ecosystem: EcosystemConfig = Field(default_factory=EcosystemConfig)
    evaluation: EvaluationConfig = Field(default_factory=EvaluationConfig)
    funnel: FunnelConfig = Field(default_factory=FunnelConfig)
    fitness: FitnessConfig = Field(default_factory=FitnessConfig)
    trigger: TriggerConfig = Field(default_factory=TriggerConfig)
    tasks: list[TaskSpec] = Field(default_factory=list)

    @field_validator("tasks")
    @classmethod
    def validate_graders(cls, tasks: list[TaskSpec]) -> list[TaskSpec]:
        for task in tasks:
            if any(g.type == "llm_judge" for g in task.graders):
                raise ValueError(f"Task {task.id}: llm_judge is not implemented")
        return tasks

    @classmethod
    def from_yaml(cls, path: Path) -> BenchConfig:
        raw = yaml.safe_load(path.read_text(encoding="utf-8"))
        return cls.model_validate(raw)

    def tasks_by_split(self, split: Literal["train", "holdout"]) -> list[TaskSpec]:
        return [t for t in self.tasks if t.split == split]


# ---------------------------------------------------------------------------
# Primitive 3: EvalReceipt & Trajectory
# ---------------------------------------------------------------------------


class ObservabilityLevel(str, Enum):
    L1_BLACKBOX = "L1_BLACKBOX"
    L2_TOOLS = "L2_TOOLS"
    L3_FULL = "L3_FULL"


class RunMetrics(BaseModel):
    duration_ms: int = 0
    turns: int = 0
    input_tokens: int = 0
    output_tokens: int = 0
    cached_tokens: int = 0
    cost_usd: float = 0.0


class ScriptInvocation(BaseModel):
    path: str
    exit_code: int = 0
    count: int = 1


class SkillUsage(BaseModel):
    source: str = "runner_trace"
    skill_md_read: bool = False
    references_read: list[str] = Field(default_factory=list)
    scripts_executed: list[ScriptInvocation] = Field(default_factory=list)


class TrajectoryStep(BaseModel):
    seq: int
    kind: Literal["llm_turn", "tool_call", "tool_result", "system_event"]
    content: str | None = None
    thinking: str | None = None
    tool_category: Literal["bash", "read", "write", "edit", "search", "other"] | None = None
    raw_tool_name: str | None = None
    args: dict[str, Any] = Field(default_factory=dict)
    call_seq: int | None = None
    is_error: bool = False
    exit_code: int | None = None
    output_preview: str | None = None


class GraderResult(BaseModel):
    type: str
    weight: float
    score: float
    reason: str


class WorkspaceDiff(BaseModel):
    created: list[str] = Field(default_factory=list)
    modified: list[str] = Field(default_factory=list)
    deleted: list[str] = Field(default_factory=list)


class Trajectory(BaseModel):
    schema_version: str = "3"
    trajectory_id: str
    skill_sha256: str
    task_id: str
    runner_adapter: str
    model: str
    observability_level: ObservabilityLevel = ObservabilityLevel.L3_FULL
    status: Literal["completed", "timeout", "max_turns_exceeded", "runtime_error"] = "completed"
    metrics: RunMetrics = Field(default_factory=RunMetrics)
    skill_usage: SkillUsage = Field(default_factory=SkillUsage)
    steps: list[TrajectoryStep] = Field(default_factory=list)
    workspace_diff: WorkspaceDiff = Field(default_factory=WorkspaceDiff)
    artifact_score: float | None = None
    score: float = 0.0
    passed: bool = False
    grader_results: list[GraderResult] = Field(default_factory=list)


class EvalReceipt(BaseModel):
    """Content-addressed multi-trial evaluation receipt for one (skill, task) pair."""

    eval_key: str
    skill_sha256: str
    task_id: str
    observability_level: ObservabilityLevel = ObservabilityLevel.L3_FULL
    trials: int = 1
    mean_score: float = 0.0
    std_score: float = 0.0
    robust_score: float = 0.0
    baseline_score: float | None = None
    lift_vs_baseline: float | None = None
    is_flaky: bool = False
    total_cost_usd: float = 0.0
    total_tokens: int = 0
    runs: list[Trajectory] = Field(default_factory=list)
    from_cache: bool = False


class FailureDigest(BaseModel):
    """Compressed high-SNR text gradient distilled from an EvalReceipt."""

    task_id: str
    prompt: str
    robust_score: float
    lift_vs_baseline: float | None
    is_flaky: bool
    skill_usage: SkillUsage
    error_steps: list[str] = Field(default_factory=list)
    failed_graders: list[str] = Field(default_factory=list)
    final_turn_summary: str = ""


class EvalSummary(BaseModel):
    skill_sha256: str
    split: Literal["smoke", "train", "holdout"]
    fitness: float
    mean_task_score: float
    mean_lift: float | None
    trigger_score: float | None = None
    must_pass_ok: bool = True
    failed_must_pass: list[str] = Field(default_factory=list)
    per_task_scores: dict[str, float] = Field(default_factory=dict)
    total_cost_usd: float = 0.0
    receipts: list[EvalReceipt] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# Primitive 4: MutationEvent (Causal Ledger & Negative Memory)
# ---------------------------------------------------------------------------


class MutationOperator(str, Enum):
    PATCH_DOC = "PATCH_DOC"
    PATCH_SCRIPT = "PATCH_SCRIPT"
    SCRIPTIFY = "SCRIPTIFY"
    ROUTE = "ROUTE"
    CROSSOVER = "CROSSOVER"
    ABLATE = "ABLATE"


class MutationDiagnosis(BaseModel):
    target_tasks: list[str] = Field(default_factory=list)
    root_cause: str
    hypothesis: str


class MutationOutcome(BaseModel):
    verdict: Literal[
        "accepted",
        "rejected_linter",
        "rejected_script_test",
        "rejected_smoke",
        "rejected_regression",
        "rejected_no_gain",
    ]
    fitness_delta: float = 0.0
    improved_tasks: list[str] = Field(default_factory=list)
    regressed_tasks: list[str] = Field(default_factory=list)
    lesson_learned: str = ""


class MutationEvent(BaseModel):
    """Immutable record of every mutation attempt — powers negative memory & Meta-DGM."""

    mutation_id: str
    evolver_skill_sha: str = "builtin_evolver_v1"
    parent_shas: list[str]
    child_sha: str | None = None
    operator: MutationOperator
    blast_radius: Literal["description", "single_section", "single_script", "multi_file"] = (
        "single_section"
    )
    diagnosis: MutationDiagnosis
    files_changed: list[str] = Field(default_factory=list)
    skill_md_line_delta: int = 0
    outcome: MutationOutcome
    cost_usd: float = 0.0
    roi_gain_per_dollar: float = 0.0
    created_at: str = Field(default_factory=utc_now_iso)
