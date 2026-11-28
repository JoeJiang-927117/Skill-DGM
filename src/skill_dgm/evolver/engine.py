"""Skill-DGM Evolution Engine: 6-stage funnel, atomic mutation, ABLATE, and ledger."""

from __future__ import annotations

import math
import random
import re
import tempfile
import uuid
from abc import ABC, abstractmethod
from dataclasses import dataclass
from pathlib import Path
from typing import Literal

from skill_dgm.costs import BudgetExhausted, RunBudget, active_budget, check_budget, record_cost
from skill_dgm.archive.store import ArchiveNode, ArchiveStore
from skill_dgm.eval.evaluator import Evaluator, distill_failures
from skill_dgm.models import (
    BenchConfig,
    EvalSummary,
    FailureDigest,
    MutationDiagnosis,
    MutationEvent,
    MutationOperator,
    MutationOutcome,
    SkillSnapshot,
)
from skill_dgm.skill.linter import lint_skill, run_script_self_tests
from skill_dgm.skill.package import (
    copy_skill_clean,
    diff_skill_dirs,
    load_skill_snapshot,
    parse_skill_md,
    render_skill_md,
)


@dataclass
class MutationProposal:
    operator: MutationOperator
    blast_radius: Literal["description", "single_section", "single_script", "multi_file"]
    diagnosis: MutationDiagnosis
    evolver_skill_sha: str = "builtin_evolver_v1"
    mutation_cost_usd: float = 0.002


class Mutator(ABC):
    """Proposes a single atomic mutation directly into `candidate_dir` (copied from parent)."""

    reports_request_cost = False

    @abstractmethod
    def propose(
        self,
        *,
        parent_dir: Path,
        candidate_dir: Path,
        parent_snapshot: SkillSnapshot,
        digests: list[FailureDigest],
        negative_lessons: list[str],
    ) -> MutationProposal | None:
        """Apply one atomic mutation in `candidate_dir` and return its proposal metadata."""


class HeuristicDemoMutator(Mutator):
    """Zero-API deterministic mutator for verifying the full Skill-DGM loop locally.

    Demonstrates the real Skill-DGM progression:
    1. If tasks fail and no deterministic script exists -> SCRIPTIFY (adds scripts/normalize_csv.py
       + L1 self-tests under scripts/tests/test_normalize_csv.py).
    2. If script exists but dates/BOM/NULL still fail -> PATCH_SCRIPT.
    3. If description is missing key trigger vocabulary -> ROUTE.
    """

    def propose(
        self,
        *,
        parent_dir: Path,
        candidate_dir: Path,
        parent_snapshot: SkillSnapshot,
        digests: list[FailureDigest],
        negative_lessons: list[str],
    ) -> MutationProposal | None:
        skill_md = candidate_dir / "SKILL.md"
        text = skill_md.read_text(encoding="utf-8")
        fm, body = parse_skill_md(text)
        script_file = candidate_dir / "scripts" / "normalize_csv.py"
        failed_ids = [d.task_id for d in digests]
        combined_reasons = " ".join(r for d in digests for r in d.failed_graders).lower()

        # Operator 1: SCRIPTIFY when no script exists yet and execution tasks are failing
        if digests and not script_file.is_file():
            script_file.parent.mkdir(parents=True, exist_ok=True)
            script_file.write_text(
                '''"""Deterministic CSV cleaner generated via Skill-DGM SCRIPTIFY."""

from __future__ import annotations

import csv
import re
import sys
from pathlib import Path

DATE_SLASH_RE = re.compile(r"^(\\d{4})/(\\d{1,2})/(\\d{1,2})$")


def normalize_cell(value: str) -> str:
    stripped = value.strip()
    if stripped in {"NULL", "NaN", "N/A", "null"}:
        return ""
    m = DATE_SLASH_RE.match(stripped)
    if m:
        year, month, day = int(m.group(1)), int(m.group(2)), int(m.group(3))
        return f"{year:04d}-{month:02d}-{day:02d}"
    return stripped


def clean_csv(src: Path, dst: Path) -> None:
    raw = src.read_bytes().decode("utf-8-sig")
    rows = list(csv.reader(raw.splitlines()))
    cleaned = [[normalize_cell(cell) for cell in row] for row in rows]
    with dst.open("w", encoding="utf-8", newline="") as fh:
        writer = csv.writer(fh)
        writer.writerows(cleaned)


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("Usage: normalize_csv.py <raw.csv> <clean.csv>")
    clean_csv(Path(sys.argv[1]), Path(sys.argv[2]))
''',
                encoding="utf-8",
            )
            # Also generate an L1 script self-test (verified with 0 LLM tokens)
            test_dir = candidate_dir / "scripts" / "tests"
            test_dir.mkdir(parents=True, exist_ok=True)
            (test_dir / "test_normalize_csv.py").write_text(
                '''import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from normalize_csv import normalize_cell


class TestNormalizeCSV(unittest.TestCase):
    def test_dates_and_nulls(self):
        self.assertEqual(normalize_cell("2024/3/5"), "2024-03-05")
        self.assertEqual(normalize_cell("NULL"), "")
        self.assertEqual(normalize_cell("NaN"), "")
        self.assertEqual(normalize_cell("Alice"), "Alice")


if __name__ == "__main__":
    unittest.main()
''',
                encoding="utf-8",
            )
            if "normalize_csv.py" not in body:
                body = (
                    body.rstrip()
                    + "\n\n## Deterministic Execution\n"
                    + "Always run `python scripts/normalize_csv.py raw.csv clean.csv` "
                    + "to strip UTF-8 BOM, clear NULL/NaN placeholders, and normalize YYYY/M/D dates.\n"
                )
            skill_md.write_text(render_skill_md(fm, body), encoding="utf-8")
            return MutationProposal(
                operator=MutationOperator.SCRIPTIFY,
                blast_radius="single_script",
                diagnosis=MutationDiagnosis(
                    target_tasks=failed_ids,
                    root_cause=f"Ad-hoc inline cleanup failed graders ({combined_reasons[:160]}).",
                    hypothesis="Extract deterministic scripts/normalize_csv.py with L1 unit tests and invoke it from SKILL.md.",
                ),
            )

        # Operator 2: ROUTE only if description lacks trigger keywords and wasn't already rejected
        desc = str(fm.get("description", ""))
        route_rejected = any("ROUTE" in lesson or "No fitness gain" in lesson for lesson in negative_lessons)
        if not route_rejected and ("utf-8" not in desc.lower() or "date" not in desc.lower()):
            fm["description"] = (
                "Clean and normalize CSV files: strip UTF-8 BOM, standardize dates to YYYY-MM-DD, "
                "and remove NULL/NaN placeholders."
            )
            skill_md.write_text(render_skill_md(fm, body), encoding="utf-8")
            return MutationProposal(
                operator=MutationOperator.ROUTE,
                blast_radius="description",
                diagnosis=MutationDiagnosis(
                    target_tasks=failed_ids,
                    root_cause="Description under-specifies UTF-8 BOM and date normalization triggers.",
                    hypothesis="Sharpen frontmatter description within ecosystem token cap.",
                ),
            )

        return None


def split_markdown_sections(body: str) -> list[tuple[str, str]]:
    """Split markdown body into (heading, full_section_text) chunks for leave-one-out ABLATE."""
    pattern = re.compile(r"(?m)^(?=##\s+)")
    parts = [p for p in pattern.split(body.strip()) if p.strip()]
    sections: list[tuple[str, str]] = []
    for part in parts:
        first_line = part.splitlines()[0].strip()
        heading = first_line if first_line.startswith("##") else "(preamble)"
        sections.append((heading, part.strip()))
    return sections


class EvolutionEngine:
    """Runs the Darwin Gödel Machine evolution loop over standard Skill packages."""

    def __init__(
        self,
        *,
        bench: BenchConfig,
        evaluator: Evaluator,
        archive: ArchiveStore,
        mutator: Mutator,
        seed: int = 42,
    ) -> None:
        self.bench = bench
        self.evaluator = evaluator
        self.archive = archive
        self.mutator = mutator
        self.rng = random.Random(seed)
        self._champions_since_ablate = 0
        self.last_cost_usd = 0.0
        self.budget_exhausted = False

    def _record_event(
        self,
        *,
        proposal: MutationProposal,
        parent_shas: list[str],
        child_sha: str | None,
        files_changed: list[str],
        line_delta: int,
        outcome: MutationOutcome,
        cost_usd: float,
    ) -> MutationEvent:
        roi = round(outcome.fitness_delta / max(cost_usd, 1e-4), 4)
        event = MutationEvent(
            mutation_id=f"mut_{uuid.uuid4().hex[:8]}",
            evolver_skill_sha=proposal.evolver_skill_sha,
            parent_shas=parent_shas,
            child_sha=child_sha,
            operator=proposal.operator,
            blast_radius=proposal.blast_radius,
            diagnosis=proposal.diagnosis,
            files_changed=files_changed,
            skill_md_line_delta=line_delta,
            outcome=outcome,
            cost_usd=round(cost_usd, 6),
            roi_gain_per_dollar=roi,
        )
        self.archive.append_mutation(event)
        return event

    def _evaluate_candidate_through_funnel(
        self,
        *,
        parent_node: ArchiveNode,
        parent_dir: Path,
        candidate_dir: Path,
        proposal: MutationProposal,
        generation: int,
    ) -> tuple[ArchiveNode | None, MutationEvent]:
        """Run L0 -> L1 -> L3 -> L4 funnel and record causal MutationEvent."""
        files_changed, line_delta = diff_skill_dirs(parent_dir, candidate_dir)
        parent_sha = parent_node.snapshot.sha256

        # L0: Static & Ecosystem Linter (0 USD)
        lint = lint_skill(candidate_dir, self.bench.ecosystem)
        if not lint.passed:
            event = self._record_event(
                proposal=proposal,
                parent_shas=[parent_sha],
                child_sha=None,
                files_changed=files_changed,
                line_delta=line_delta,
                outcome=MutationOutcome(
                    verdict="rejected_linter",
                    lesson_learned="L0 lint failed: " + "; ".join(lint.errors),
                ),
                cost_usd=proposal.mutation_cost_usd,
            )
            return None, event

        # L1: Script self-tests (0 USD)
        if self.bench.funnel.run_script_self_tests:
            ok, out = run_script_self_tests(candidate_dir)
            if not ok:
                event = self._record_event(
                    proposal=proposal,
                    parent_shas=[parent_sha],
                    child_sha=None,
                    files_changed=files_changed,
                    line_delta=line_delta,
                    outcome=MutationOutcome(
                        verdict="rejected_script_test",
                        lesson_learned=f"L1 script unit test failed: {out[:200]}",
                    ),
                    cost_usd=proposal.mutation_cost_usd,
                )
                return None, event

        child_snap = load_skill_snapshot(candidate_dir, parent_shas=(parent_sha,))
        if child_snap.sha256 == parent_sha or self.archive.get_node(child_snap.sha256) is not None:
            event = self._record_event(
                proposal=proposal,
                parent_shas=[parent_sha],
                child_sha=child_snap.sha256,
                files_changed=files_changed,
                line_delta=line_delta,
                outcome=MutationOutcome(
                    verdict="rejected_no_gain",
                    lesson_learned="Duplicate snapshot already exists in archive.",
                ),
                cost_usd=proposal.mutation_cost_usd,
            )
            return None, event

        # L3: Smoke + parent failed tasks
        parent_failed = [
            tid for tid, sc in parent_node.per_task_scores.items() if sc < 0.999
        ]
        smoke_summary = self.evaluator.evaluate_skill(
            skill_dir=candidate_dir,
            snapshot=child_snap,
            split="smoke",
            extra_task_ids=parent_failed,
        )
        total_cost = proposal.mutation_cost_usd + smoke_summary.total_cost_usd

        # Early must_pass regression gate at L3 (saves full L4 cost + sharp negative memory)
        if parent_node.must_pass_ok and not smoke_summary.must_pass_ok:
            event = self._record_event(
                proposal=proposal,
                parent_shas=[parent_sha],
                child_sha=child_snap.sha256,
                files_changed=files_changed,
                line_delta=line_delta,
                outcome=MutationOutcome(
                    verdict="rejected_regression",
                    fitness_delta=round(smoke_summary.fitness - parent_node.fitness, 4),
                    regressed_tasks=smoke_summary.failed_must_pass,
                    lesson_learned=(
                        f"Broke must_pass tasks {smoke_summary.failed_must_pass} at L3 smoke "
                        f"while attempting: {proposal.diagnosis.hypothesis}"
                    ),
                ),
                cost_usd=total_cost,
            )
            return None, event

        if smoke_summary.mean_task_score < self.bench.evaluation.promote_threshold and (
            smoke_summary.mean_task_score < parent_node.mean_task_score
        ):
            event = self._record_event(
                proposal=proposal,
                parent_shas=[parent_sha],
                child_sha=child_snap.sha256,
                files_changed=files_changed,
                line_delta=line_delta,
                outcome=MutationOutcome(
                    verdict="rejected_smoke",
                    fitness_delta=round(smoke_summary.fitness - parent_node.fitness, 4),
                    lesson_learned=(
                        f"Failed L3 smoke gate (score={smoke_summary.mean_task_score:.2f} < "
                        f"threshold {self.bench.evaluation.promote_threshold:.2f})."
                    ),
                ),
                cost_usd=total_cost,
            )
            return None, event

        # L4: Full train evaluation
        full_summary = self.evaluator.evaluate_skill(
            skill_dir=candidate_dir,
            snapshot=child_snap,
            split="train",
        )
        total_cost += full_summary.total_cost_usd
        delta = round(full_summary.fitness - parent_node.fitness, 4)

        improved = [
            tid
            for tid, sc in full_summary.per_task_scores.items()
            if sc > parent_node.per_task_scores.get(tid, 0.0) + 1e-6
        ]
        regressed = [
            tid
            for tid, sc in full_summary.per_task_scores.items()
            if sc < parent_node.per_task_scores.get(tid, 0.0) - 1e-6
        ]

        # Must-pass regression gate
        if parent_node.must_pass_ok and not full_summary.must_pass_ok:
            event = self._record_event(
                proposal=proposal,
                parent_shas=[parent_sha],
                child_sha=child_snap.sha256,
                files_changed=files_changed,
                line_delta=line_delta,
                outcome=MutationOutcome(
                    verdict="rejected_regression",
                    fitness_delta=delta,
                    improved_tasks=improved,
                    regressed_tasks=regressed or full_summary.failed_must_pass,
                    lesson_learned=(
                        f"Broke must_pass tasks {full_summary.failed_must_pass} "
                        f"while attempting: {proposal.diagnosis.hypothesis}"
                    ),
                ),
                cost_usd=total_cost,
            )
            return None, event

        # Accept if fitness improved OR child becomes a new specialist on any task
        current_best_per_task: dict[str, float] = {}
        for n in self.archive.load_nodes():
            for tid, sc in n.per_task_scores.items():
                current_best_per_task[tid] = max(current_best_per_task.get(tid, -1.0), sc)
        is_new_specialist = any(
            sc > current_best_per_task.get(tid, -1.0) + 1e-6
            for tid, sc in full_summary.per_task_scores.items()
        )
        is_ablate_win = (
            proposal.operator == MutationOperator.ABLATE
            and full_summary.mean_task_score >= parent_node.mean_task_score - 1e-6
            and line_delta < 0
        )

        if delta > 0 or is_new_specialist or is_ablate_win:
            self.archive.save_snapshot_dir(candidate_dir, child_snap)
            node = self.archive.add_node(child_snap, full_summary, generation=generation)
            event = self._record_event(
                proposal=proposal,
                parent_shas=[parent_sha],
                child_sha=child_snap.sha256,
                files_changed=files_changed,
                line_delta=line_delta,
                outcome=MutationOutcome(
                    verdict="accepted",
                    fitness_delta=delta,
                    improved_tasks=improved,
                    regressed_tasks=regressed,
                    lesson_learned=f"Accepted {proposal.operator.value} (delta={delta:+.4f}).",
                ),
                cost_usd=total_cost,
            )
            return node, event

        event = self._record_event(
            proposal=proposal,
            parent_shas=[parent_sha],
            child_sha=child_snap.sha256,
            files_changed=files_changed,
            line_delta=line_delta,
            outcome=MutationOutcome(
                verdict="rejected_no_gain",
                fitness_delta=delta,
                improved_tasks=improved,
                regressed_tasks=regressed,
                lesson_learned=f"No fitness gain (delta={delta:+.4f}) from: {proposal.diagnosis.hypothesis}",
            ),
            cost_usd=total_cost,
        )
        return None, event

    def run_ablation(self, champion_node: ArchiveNode, generation: int) -> ArchiveNode | None:
        """L5 Empirical ABLATE: leave-one-out removal of SKILL.md ## sections (fattest first)."""
        champ_dir = self.archive.snapshot_path(champion_node.snapshot.sha256)
        text = (champ_dir / "SKILL.md").read_text(encoding="utf-8")
        fm, body = parse_skill_md(text)
        sections = split_markdown_sections(body)
        removable = [
            (i, h, len(sec)) for i, (h, sec) in enumerate(sections) if h.startswith("##")
        ]
        if len(removable) < 2:
            return None

        # Prioritize testing the longest/fattest suspected bloat sections first
        removable.sort(key=lambda item: item[2], reverse=True)

        for idx, heading, _ in removable:
            pruned_body = "\n\n".join(sec for i, (_, sec) in enumerate(sections) if i != idx)
            with tempfile.TemporaryDirectory(prefix="skill_dgm_ablate_") as tmp:
                cand_dir = Path(tmp) / "candidate"
                copy_skill_clean(champ_dir, cand_dir)
                (cand_dir / "SKILL.md").write_text(
                    render_skill_md(fm, pruned_body), encoding="utf-8"
                )
                proposal = MutationProposal(
                    operator=MutationOperator.ABLATE,
                    blast_radius="single_section",
                    diagnosis=MutationDiagnosis(
                        target_tasks=[],
                        root_cause=f"Test whether section '{heading}' is hitchhiking bloat.",
                        hypothesis=f"Remove '{heading}' via leave-one-out ablation without losing task score.",
                    ),
                    mutation_cost_usd=0.0,
                )
                new_node, _ = self._evaluate_candidate_through_funnel(
                    parent_node=champion_node,
                    parent_dir=champ_dir,
                    candidate_dir=cand_dir,
                    proposal=proposal,
                    generation=generation,
                )
                if new_node is not None:
                    return new_node
        return None

    def initialize(self, seed_skill_dir: Path) -> ArchiveNode:
        """Register and evaluate generation 0 seed Skill."""
        if active_budget.get() is not None:
            return self._initialize(seed_skill_dir)
        token = active_budget.set(RunBudget(math.inf, self.archive.state_dir / "costs.jsonl"))
        try:
            return self._initialize(seed_skill_dir)
        finally:
            active_budget.reset(token)

    def _initialize(self, seed_skill_dir: Path) -> ArchiveNode:
        lint = lint_skill(seed_skill_dir, self.bench.ecosystem)
        if not lint.passed:
            raise ValueError("Seed skill failed L0 lint: " + "; ".join(lint.errors))

        self.archive.bind_experiment(self.evaluator.experiment_fingerprint())
        snap = load_skill_snapshot(seed_skill_dir)
        existing = self.archive.get_node(snap.sha256)
        if existing is not None:
            return existing

        self.archive.save_snapshot_dir(seed_skill_dir, snap)
        summary = self.evaluator.evaluate_skill(
            skill_dir=seed_skill_dir,
            snapshot=snap,
            split="train",
        )
        return self.archive.add_node(snap, summary, generation=0)

    def run(
        self,
        *,
        seed_skill_dir: Path,
        generations: int = 5,
        budget_usd: float = 5.0,
    ) -> list[MutationEvent]:
        """Execute up to `generations` evolutionary steps under `budget_usd`."""
        if not math.isfinite(budget_usd) or budget_usd < 0:
            raise ValueError("Budget must be a finite non-negative amount.")
        events: list[MutationEvent] = []
        budget = RunBudget(budget_usd, self.archive.state_dir / "costs.jsonl")
        self.budget_exhausted = False
        token = active_budget.set(budget)
        try:
            self.initialize(seed_skill_dir)
            self._run_generations(generations, events)
        except BudgetExhausted:
            self.budget_exhausted = True
        finally:
            self.last_cost_usd = budget.spent
            active_budget.reset(token)
        return events

    def _run_generations(self, generations: int, events: list[MutationEvent]) -> None:
        train_tasks = self.bench.tasks_by_split("train")

        for gen in range(1, generations + 1):
            check_budget()

            parent_node = self.archive.select_parent(rng=self.rng)
            parent_dir = self.archive.snapshot_path(parent_node.snapshot.sha256)

            # Re-hydrate cached summary to distill failure digests cleanly
            parent_summary = self.evaluator.evaluate_skill(
                skill_dir=parent_dir,
                snapshot=parent_node.snapshot,
                split="train",
            )
            digests = distill_failures(parent_summary, train_tasks)
            negative_lessons = self.archive.get_negative_lessons(parent_node.snapshot.sha256)

            # If selected parent already aces all train tasks & trigger checks, run ABLATE directly
            if not digests and (parent_summary.trigger_score is None or parent_summary.trigger_score >= 0.999):
                pruned = self.run_ablation(parent_node, generation=gen)
                if pruned is not None:
                    continue

            with tempfile.TemporaryDirectory(prefix="skill_dgm_mut_") as tmp:
                cand_dir = Path(tmp) / "candidate"
                copy_skill_clean(parent_dir, cand_dir)
                check_budget()
                proposal = self.mutator.propose(
                    parent_dir=parent_dir,
                    candidate_dir=cand_dir,
                    parent_snapshot=parent_node.snapshot,
                    digests=digests,
                    negative_lessons=negative_lessons,
                )
                if proposal is None:
                    # Nothing left to mutate via heuristic; try empirical ABLATE on best node
                    best = self.archive.best_node() or parent_node
                    if best is not None:
                        pruned = self.run_ablation(best, generation=gen)
                        if pruned is not None:
                            continue
                    break

                if not self.mutator.reports_request_cost:
                    record_cost("mutator", proposal.mutation_cost_usd)
                new_node, event = self._evaluate_candidate_through_funnel(
                    parent_node=parent_node,
                    parent_dir=parent_dir,
                    candidate_dir=cand_dir,
                    proposal=proposal,
                    generation=gen,
                )
                events.append(event)

                if new_node is not None:
                    self._champions_since_ablate += 1
                    if (
                        self.bench.funnel.ablate_every_n_champions > 0
                        and self._champions_since_ablate >= self.bench.funnel.ablate_every_n_champions
                    ):
                        self._champions_since_ablate = 0
                        self.run_ablation(new_node, generation=gen)
