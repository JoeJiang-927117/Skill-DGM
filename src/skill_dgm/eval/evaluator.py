"""Sandbox Evaluator: isolated workspaces, post-execution graders, caching, and Lift."""

from __future__ import annotations

import hashlib
import json
import math
import os
import re
import shutil
import tempfile
from pathlib import Path
from typing import Literal

from skill_dgm.archive.store import ArchiveStore
from skill_dgm.costs import check_budget, record_cost
from skill_dgm.models import (
    BenchConfig,
    EvalReceipt,
    EvalSummary,
    FailureDigest,
    GraderResult,
    GraderSpec,
    SkillSnapshot,
    TaskSpec,
    Trajectory,
    WorkspaceDiff,
)
from skill_dgm.runners.base import AgentRunner
from skill_dgm.sandbox import IMAGE, check_workspace, run_isolated, runner_network
from skill_dgm.skill.package import copy_skill_clean


def compute_eval_key(
    *,
    skill_sha256: str,
    task_hash: str,
    seed: int,
    trials: int,
    runner_adapter: str,
    model_name: str,
) -> str:
    raw = f"{skill_sha256}|{task_hash}|{seed}|{trials}|{runner_adapter}|{model_name}"
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()[:24]


def _snapshot_workspace_files(workspace: Path) -> dict[str, bytes]:
    check_workspace(workspace)
    result: dict[str, bytes] = {}
    for p in workspace.rglob("*"):
        if p.is_file():
            with p.open("rb") as stream:
                result[p.relative_to(workspace).as_posix()] = hashlib.file_digest(stream, "sha256").digest()
    return result


def _compute_workspace_diff(
    before: dict[str, bytes], after: dict[str, bytes]
) -> WorkspaceDiff:
    created = sorted(k for k in after if k not in before)
    deleted = sorted(k for k in before if k not in after)
    modified = sorted(k for k in after if k in before and after[k] != before[k])
    return WorkspaceDiff(created=created, modified=modified, deleted=deleted)


def _run_file_assert(grader: GraderSpec, workspace: Path) -> GraderResult:
    if not grader.checks:
        return GraderResult(type="file_assert", weight=grader.weight, score=1.0, reason="No checks.")

    passed_count = 0
    failures: list[str] = []
    for chk in grader.checks:
        target = workspace / chk.path
        ok = True
        if chk.exists and not target.is_file():
            failures.append(f"Missing expected file '{chk.path}'")
            ok = False
        elif not chk.exists and target.is_file():
            failures.append(f"Unexpected file '{chk.path}' exists")
            ok = False
        elif target.is_file():
            raw_bytes = target.read_bytes()
            if chk.encoding:
                try:
                    # Reject UTF-8 BOM if plain utf-8 was requested
                    if chk.encoding.lower() == "utf-8" and raw_bytes.startswith(b"\xef\xbb\xbf"):
                        failures.append(f"'{chk.path}' still contains UTF-8 BOM bytes")
                        ok = False
                    text = raw_bytes.decode(chk.encoding)
                except UnicodeDecodeError as exc:
                    failures.append(f"'{chk.path}' failed {chk.encoding} decode: {exc}")
                    ok = False
                    text = ""
            else:
                text = raw_bytes.decode("utf-8", errors="replace")

            if ok:
                for sub in chk.contains:
                    if sub not in text:
                        failures.append(f"'{chk.path}' missing substring {sub!r}")
                        ok = False
                for bad in chk.not_contains:
                    if bad in text:
                        failures.append(f"'{chk.path}' still contains forbidden {bad!r}")
                        ok = False
                if chk.regex_match and not re.search(chk.regex_match, text):
                    failures.append(f"'{chk.path}' did not match regex /{chk.regex_match}/")
                    ok = False

        if ok:
            passed_count += 1

    score = passed_count / len(grader.checks)
    reason = (
        f"All {len(grader.checks)} file assertions passed."
        if not failures
        else "; ".join(failures)
    )
    return GraderResult(type="file_assert", weight=grader.weight, score=score, reason=reason)


def _run_command_grader(
    grader: GraderSpec, workspace: Path, bench_dir: Path, timeout_sec: int
) -> GraderResult:
    if not grader.run:
        return GraderResult(type="command", weight=grader.weight, score=0.0, reason="Empty command.")

    proc = run_isolated(
        ["sh", "-c", grader.run], workspace=workspace, bench=bench_dir, timeout=timeout_sec
    )
    stdout_lines = [ln.strip() for ln in proc.stdout.splitlines() if ln.strip()]
    if stdout_lines:
        try:
            parsed = json.loads(stdout_lines[-1])
            if isinstance(parsed, dict) and "score" in parsed:
                score = max(0.0, min(1.0, float(parsed["score"])))
                reason = str(parsed.get("reason", "Structured command grader result."))
                return GraderResult(type="command", weight=grader.weight, score=score, reason=reason)
        except json.JSONDecodeError:
            pass

    score = 1.0 if proc.returncode == 0 else 0.0
    detail = (proc.stdout + " " + proc.stderr).strip()[:300]
    reason = detail or f"exit_code={proc.returncode}"
    return GraderResult(type="command", weight=grader.weight, score=score, reason=reason)


class Evaluator:
    """Runs tasks in isolated sandboxes with content-addressed caching & Baseline Lift."""

    def __init__(
        self,
        bench: BenchConfig,
        bench_dir: Path,
        runner: AgentRunner,
        archive: ArchiveStore,
    ) -> None:
        self.bench = bench
        self.bench_dir = bench_dir
        self.runner = runner
        self.archive = archive

    def _prepare_workspace(self, task: TaskSpec, workspace: Path) -> None:
        if task.workspace.fixture_dir:
            src = (self.bench_dir / task.workspace.fixture_dir).resolve()
            if src.is_dir():
                shutil.copytree(src, workspace, dirs_exist_ok=True)
        for rel_path, content in task.workspace.files.items():
            dst = workspace / rel_path
            dst.parent.mkdir(parents=True, exist_ok=True)
            dst.write_text(content, encoding="utf-8")
        if task.workspace.setup_cmd:
            proc = run_isolated(["sh", "-c", task.workspace.setup_cmd], workspace=workspace, timeout=30)
            proc.check_returncode()

    def _grade_workspace(self, task: TaskSpec, workspace: Path) -> tuple[float, list[GraderResult]]:
        results: list[GraderResult] = []
        for grader in task.graders:
            if grader.type == "file_assert":
                results.append(_run_file_assert(grader, workspace))
            elif grader.type == "command":
                results.append(
                    _run_command_grader(
                        grader,
                        workspace,
                        self.bench_dir,
                        self.bench.runtime.sandbox.timeout_sec,
                    )
                )
            else:
                raise ValueError(f"Unsupported grader: {grader.type}")
        total_weight = sum(r.weight for r in results) or 1.0
        weighted = sum(r.score * r.weight for r in results) / total_weight
        return round(weighted, 4), results

    def _receipt_inputs(self, task: TaskSpec, *, for_archive: bool = False) -> tuple[str, bool]:
        inputs = {
            "protocol": "docker-v2",
            "task": task.content_hash(),
            "runtime": self.bench.runtime.model_dump(mode="json"),
            "variance_penalty": self.bench.evaluation.variance_penalty,
            "endpoint": getattr(self.runner, "base_url", None),
            "max_turns": getattr(self.runner, "max_turns", None),
            "input_price": getattr(self.runner, "input_cost_per_1m", None),
            "output_price": getattr(self.runner, "output_cost_per_1m", None),
            "image": os.environ.get("SKILL_DGM_SANDBOX_IMAGE", IMAGE),
            "claude_image": os.environ.get("SKILL_DGM_CLAUDE_IMAGE"),
        }
        directories = []
        if any(g.type == "command" for g in task.graders):
            directories.append(self.bench_dir)
        if task.workspace.fixture_dir:
            directories.append(self.bench_dir / task.workspace.fixture_dir)

        digest = hashlib.sha256(json.dumps(inputs, sort_keys=True).encode())
        state = self.archive.state_dir.resolve()
        for directory in directories:
            directory = directory.resolve()
            if state.is_relative_to(directory) and not for_archive:
                return digest.hexdigest(), False
            files = self._benchmark_files(directory)
            for relative, content_digest in sorted(files.items()):
                digest.update(os.fsencode(relative) + b"\0" + content_digest)
        return digest.hexdigest(), True

    def _benchmark_files(self, directory: Path) -> dict[str, bytes]:
        state = self.archive.state_dir.resolve()
        if not state.is_relative_to(directory):
            return _snapshot_workspace_files(directory)

        # The benchmark may live beside its state directory. Engine output must
        # not invalidate the experiment on resume.
        generated = {"snapshots", "cache", "failures", "archive.json", "mutations.jsonl",
                     "costs.jsonl", "baseline.json", "experiment.json"}
        files = {}
        for parent, dirs, names in os.walk(directory):
            root = Path(parent)
            if root == state:
                dirs[:] = [name for name in dirs if name not in generated]
                names = [name for name in names if name not in generated]
            for name in dirs:
                if (root / name).is_symlink():
                    raise ValueError(f"Unsupported benchmark input: {root / name}")
            for name in names:
                path = root / name
                if path.is_symlink() or not path.is_file():
                    raise ValueError(f"Unsupported benchmark input: {path}")
                with path.open("rb") as stream:
                    files[path.relative_to(directory).as_posix()] = hashlib.file_digest(stream, "sha256").digest()
        return files

    def experiment_fingerprint(self) -> str:
        inputs = {
            "bench": self.bench.model_dump(mode="json"),
            "runner": self.runner.adapter_name,
            "model": self.runner.model_name,
            "tasks": [self._receipt_inputs(task, for_archive=True)[0] for task in self.bench.tasks],
        }
        return hashlib.sha256(json.dumps(inputs, sort_keys=True).encode()).hexdigest()

    def evaluate_task(
        self,
        *,
        skill_dir: Path | None,
        skill_sha256: str,
        task: TaskSpec,
        trials: int,
        baseline_score: float | None = None,
        seed: int = 0,
    ) -> EvalReceipt:
        if any(g.type == "llm_judge" for g in task.graders):
            raise ValueError(f"Task {task.id}: llm_judge is not implemented")
        task_hash, cacheable = self._receipt_inputs(task)
        eval_key = compute_eval_key(
            skill_sha256=skill_sha256,
            task_hash=task_hash,
            seed=seed,
            trials=trials,
            runner_adapter=self.runner.adapter_name,
            model_name=self.runner.model_name,
        )
        cached = self.archive.get_cached_receipt(eval_key) if cacheable else None
        if cached is not None:
            lift = None if baseline_score is None else round(cached.robust_score - baseline_score, 4)
            return cached.model_copy(
                update={"baseline_score": baseline_score, "lift_vs_baseline": lift}
            )

        runs: list[Trajectory] = []
        scores: list[float] = []
        total_cost = 0.0
        total_tokens = 0

        for _ in range(trials):
            with tempfile.TemporaryDirectory(prefix="skill_dgm_sandbox_") as tmp:
                tmp_path = Path(tmp)
                workspace = tmp_path / "workspace"
                workspace.mkdir()
                self._prepare_workspace(task, workspace)
                before_files = _snapshot_workspace_files(workspace)

                mounted_skill: Path | None = None
                if skill_dir is not None:
                    # Isolate a separate copy so tasks can never mutate the source Skill dir
                    mounted_skill = tmp_path / "skill_ro"
                    copy_skill_clean(skill_dir, mounted_skill)

                network_token = runner_network.set(self.bench.runtime.sandbox.network)
                try:
                    check_budget()
                    traj = self.runner.run_task(
                        skill_dir=mounted_skill,
                        skill_sha256=skill_sha256,
                        task=task,
                        workspace_dir=workspace,
                        timeout_sec=self.bench.runtime.sandbox.timeout_sec,
                    )
                finally:
                    runner_network.reset(network_token)
                if not self.runner.reports_request_cost:
                    record_cost("runner", traj.metrics.cost_usd)
                after_files = _snapshot_workspace_files(workspace)
                diff = _compute_workspace_diff(before_files, after_files)
                artifact_score, grader_results = self._grade_workspace(task, workspace)
                score = artifact_score if traj.status == "completed" else 0.0
                traj = traj.model_copy(
                    update={
                        "workspace_diff": diff,
                        "artifact_score": artifact_score,
                        "score": score,
                        "passed": score >= 0.999,
                        "grader_results": grader_results,
                    }
                )
                runs.append(traj)
                scores.append(score)
                total_cost += traj.metrics.cost_usd
                total_tokens += traj.metrics.input_tokens + traj.metrics.output_tokens

        mean_score = sum(scores) / len(scores)
        variance = sum((s - mean_score) ** 2 for s in scores) / len(scores)
        std_score = math.sqrt(variance)
        robust_score = max(0.0, mean_score - self.bench.evaluation.variance_penalty * std_score)
        is_flaky = any(s >= 0.999 for s in scores) and any(s < 0.999 for s in scores)

        receipt = EvalReceipt(
            eval_key=eval_key,
            skill_sha256=skill_sha256,
            task_id=task.id,
            observability_level=self.runner.observability_level,
            trials=trials,
            mean_score=round(mean_score, 4),
            std_score=round(std_score, 4),
            robust_score=round(robust_score, 4),
            baseline_score=baseline_score,
            lift_vs_baseline=None if baseline_score is None else round(robust_score - baseline_score, 4),
            is_flaky=is_flaky,
            total_cost_usd=round(total_cost, 6),
            total_tokens=total_tokens,
            runs=runs,
            from_cache=False,
        )
        if any(run.status != "completed" for run in runs):
            self.archive.save_failed_receipt(receipt)
        elif cacheable:
            self.archive.put_cached_receipt(receipt)
        return receipt

    @staticmethod
    def _require_completed(receipt: EvalReceipt) -> None:
        for run in receipt.runs:
            if run.status != "completed":
                raise ValueError(f"Task {receipt.task_id}: {run.status}. See failures/ in the state directory.")

    def _baseline_receipt(self, task: TaskSpec, trials: int) -> EvalReceipt:
        receipt = self.evaluate_task(
            skill_dir=None, skill_sha256="NO_SKILL_BASELINE", task=task, trials=trials,
        )
        self._require_completed(receipt)
        return receipt

    def ensure_baseline(self) -> dict[str, float]:
        return {
            task.id: self._baseline_receipt(task, 1).robust_score
            for task in self.bench.tasks_by_split("train")
        }

    def evaluate_trigger(self, snapshot: SkillSnapshot, split: Literal["train", "holdout"] = "train") -> float | None:
        """Return routing accuracy on the requested split, or None when unmeasured."""
        cases = [c for c in self.bench.trigger.cases if c.split == split]
        if not cases:
            return None

        # Deterministic keyword overlap routing baseline (replaced by LLM router in Phase 2)
        target_tokens = set(re.findall(r"[a-zA-Z0-9\u4e00-\u9fff]+", snapshot.description.lower()))
        comp_tokens = [
            set(re.findall(r"[a-zA-Z0-9\u4e00-\u9fff]+", c.description.lower()))
            for c in self.bench.ecosystem.companion_skills
        ]

        correct = 0
        for case in cases:
            prompt_tokens = set(re.findall(r"[a-zA-Z0-9\u4e00-\u9fff]+", case.prompt.lower()))
            t_overlap = len(prompt_tokens & target_tokens)
            max_comp = max((len(prompt_tokens & ct) for ct in comp_tokens), default=0)
            predicted_trigger = t_overlap > max_comp and t_overlap > 0
            if (case.expected == "trigger" and predicted_trigger) or (
                case.expected == "ignore" and not predicted_trigger
            ):
                correct += 1
        return round(correct / len(cases), 4)

    def evaluate_skill(
        self,
        *,
        skill_dir: Path,
        snapshot: SkillSnapshot,
        split: Literal["smoke", "train", "holdout"] = "train",
        extra_task_ids: list[str] | None = None,
    ) -> EvalSummary:
        if split == "smoke":
            smoke_tags = set(self.bench.evaluation.smoke_tags)
            extra = set(extra_task_ids or [])
            tasks = [
                t
                for t in self.bench.tasks_by_split("train")
                if (set(t.tags) & smoke_tags) or (t.id in extra)
            ]
            if not tasks:
                tasks = self.bench.tasks_by_split("train")[:2]
            trials = self.bench.evaluation.trials.smoke
        else:
            tasks = self.bench.tasks_by_split(split)
            trials = (
                self.bench.evaluation.trials.train
                if split == "train"
                else self.bench.evaluation.trials.holdout
            )

        receipts: list[EvalReceipt] = []
        per_task_scores: dict[str, float] = {}
        failed_must_pass: list[str] = []
        weighted_sum = 0.0
        total_weight = 0.0
        lift_sum = 0.0
        total_cost = 0.0
        total_tokens = 0

        for task in tasks:
            base = None
            if self.bench.evaluation.run_no_skill_baseline:
                control = self._baseline_receipt(task, trials)
                base = control.robust_score
                if not control.from_cache:
                    total_cost += control.total_cost_usd
            receipt = self.evaluate_task(
                skill_dir=skill_dir,
                skill_sha256=snapshot.sha256,
                task=task,
                trials=trials,
                baseline_score=base,
            )
            self._require_completed(receipt)
            receipts.append(receipt)
            per_task_scores[task.id] = receipt.robust_score
            weighted_sum += receipt.robust_score * task.weight
            total_weight += task.weight
            if receipt.lift_vs_baseline is not None:
                lift_sum += receipt.lift_vs_baseline
            if not receipt.from_cache:
                total_cost += receipt.total_cost_usd
            total_tokens += receipt.total_tokens
            if task.must_pass and receipt.robust_score < 0.999:
                failed_must_pass.append(task.id)

        mean_task_score = (weighted_sum / total_weight) if total_weight else 0.0
        mean_lift = round(lift_sum / len(receipts), 4) if receipts and self.bench.evaluation.run_no_skill_baseline else None
        trigger_score = self.evaluate_trigger(snapshot, "holdout" if split == "holdout" else "train")

        # Composite Fitness with length & token penalties
        w = self.bench.fitness.weights
        p = self.bench.fitness.penalties
        overflow_lines = max(
            0, snapshot.stats.skill_md_lines - self.bench.ecosystem.max_skill_lines
        )
        length_pen = overflow_lines * p.line_overflow_penalty
        token_pen = (total_tokens / 10000.0) * p.token_penalty_per_10k
        # Tiny tie-breaker encouraging leaner SKILL.md even below the hard line cap
        conciseness_pen = snapshot.stats.skill_md_lines * 0.0001
        # With no routing cases, assign the routing weight to measured task performance.
        routing_component = mean_task_score if trigger_score is None else trigger_score
        fitness = (
            w.task_score * mean_task_score
            + w.trigger_score * routing_component
            - length_pen
            - token_pen
            - conciseness_pen
        )

        return EvalSummary(
            skill_sha256=snapshot.sha256,
            split=split,
            fitness=round(fitness, 4),
            mean_task_score=round(mean_task_score, 4),
            mean_lift=mean_lift,
            trigger_score=trigger_score,
            must_pass_ok=len(failed_must_pass) == 0,
            failed_must_pass=failed_must_pass,
            per_task_scores=per_task_scores,
            total_cost_usd=round(total_cost, 6),
            receipts=receipts,
        )


def distill_failures(summary: EvalSummary, tasks: list[TaskSpec]) -> list[FailureDigest]:
    """Compress raw EvalReceipts into compact high-SNR FailureDigests (<1KB each)."""
    task_map = {t.id: t for t in tasks}
    digests: list[FailureDigest] = []
    for receipt in summary.receipts:
        if receipt.robust_score >= 0.999 and not receipt.is_flaky:
            continue
        task = task_map.get(receipt.task_id)
        if not task or not receipt.runs:
            continue

        # Pick worst run as primary failure evidence
        worst_run = min(receipt.runs, key=lambda r: r.score)
        error_steps = [
            f"step {s.seq} ({s.raw_tool_name or s.kind}): {s.output_preview or ''}"
            for s in worst_run.steps
            if s.is_error
        ]
        failed_graders = [
            f"[{g.type} score={g.score:.2f}] {g.reason}"
            for g in worst_run.grader_results
            if g.score < 0.999
        ]
        llm_turns = [s.content for s in worst_run.steps if s.kind == "llm_turn" and s.content]
        final_turn = llm_turns[-1][:300] if llm_turns else ""

        digests.append(
            FailureDigest(
                task_id=task.id,
                prompt=task.prompt,
                robust_score=receipt.robust_score,
                lift_vs_baseline=receipt.lift_vs_baseline,
                is_flaky=receipt.is_flaky,
                skill_usage=worst_run.skill_usage,
                error_steps=error_steps,
                failed_graders=failed_graders,
                final_turn_summary=final_turn,
            )
        )
    return digests
