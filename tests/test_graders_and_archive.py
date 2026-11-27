"""Additional tests for continuous command graders, multi-trial flakiness, DGM selector, and CLI."""

from __future__ import annotations

import json
import random
import tempfile
import unittest
from pathlib import Path

from skill_dgm.archive.store import ArchiveStore
from skill_dgm.cli import main as cli_main
from skill_dgm.eval.evaluator import Evaluator
from skill_dgm.models import (
    BenchConfig,
    EvalSummary,
    ObservabilityLevel,
    RunMetrics,
    SkillSnapshot,
    TaskSpec,
    Trajectory,
)
from skill_dgm.runners.base import AgentRunner, MockRunner
from skill_dgm.skill.linter import lint_skill, run_script_self_tests
from skill_dgm.skill.package import load_skill_snapshot

REPO_ROOT = Path(__file__).resolve().parents[1]
JSON_SKILL = REPO_ROOT / "examples" / "json-migrator-skill"
JSON_BENCH = REPO_ROOT / "examples" / "json-migrator-bench" / "bench.yaml"


class _FlakyRunner(AgentRunner):
    """Alternates between writing valid and partially invalid config_v2.json across trials."""

    adapter_name = "flaky-test"
    model_name = "flaky-v1"
    observability_level = ObservabilityLevel.L2_TOOLS

    def __init__(self) -> None:
        self.calls = 0

    def run_task(
        self,
        *,
        skill_dir: Path | None,
        skill_sha256: str,
        task: TaskSpec,
        workspace_dir: Path,
        timeout_sec: int = 120,
    ) -> Trajectory:
        self.calls += 1
        dst = workspace_dir / "config_v2.json"
        if self.calls % 2 == 1:
            # Valid v2 -> score 1.0
            payload = {
                "schema_version": 2,
                "service": "payments",
                "debug": False,
                "server": {"host": "0.0.0.0", "port": 8443},
                "tags": ["core", "finance"],
            }
        else:
            # Partially valid (port is still str, debug is still str -> 2/4 = 0.5)
            payload = {
                "schema_version": 2,
                "service": "payments",
                "debug": "false",
                "server": {"host": "0.0.0.0", "port": "8443"},
                "tags": ["core", "finance"],
            }
        dst.write_text(json.dumps(payload), encoding="utf-8")
        return Trajectory(
            trajectory_id=f"flaky_{self.calls}",
            skill_sha256=skill_sha256,
            task_id=task.id,
            runner_adapter=self.adapter_name,
            model=self.model_name,
            observability_level=self.observability_level,
            metrics=RunMetrics(turns=1, input_tokens=100, output_tokens=50, cost_usd=0.001),
        )


class TestGradersAndArchive(unittest.TestCase):
    def test_json_migrator_example_lint_and_command_grader(self) -> None:
        self.assertTrue(lint_skill(JSON_SKILL).passed)
        l1_ok, _ = run_script_self_tests(JSON_SKILL)
        self.assertTrue(l1_ok)

        with tempfile.TemporaryDirectory() as tmp:
            state_dir = Path(tmp) / ".skill-dgm"
            bench = BenchConfig.from_yaml(JSON_BENCH)
            archive = ArchiveStore(state_dir)
            evaluator = Evaluator(
                bench=bench, bench_dir=JSON_BENCH.parent, runner=MockRunner(), archive=archive
            )
            snap = load_skill_snapshot(JSON_SKILL)
            train_sum = evaluator.evaluate_skill(skill_dir=JSON_SKILL, snapshot=snap, split="train")
            holdout_sum = evaluator.evaluate_skill(
                skill_dir=JSON_SKILL, snapshot=snap, split="holdout"
            )
            self.assertAlmostEqual(train_sum.mean_task_score, 1.0)
            self.assertAlmostEqual(train_sum.mean_lift, 1.0)
            self.assertTrue(train_sum.must_pass_ok)
            self.assertAlmostEqual(holdout_sum.mean_task_score, 1.0)

    def test_multi_trial_variance_penalty_and_flaky_flag(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            bench = BenchConfig.from_yaml(JSON_BENCH)
            bench.evaluation.trials.train = 2
            bench.evaluation.run_no_skill_baseline = False
            archive = ArchiveStore(Path(tmp) / ".skill-dgm")
            evaluator = Evaluator(
                bench=bench, bench_dir=JSON_BENCH.parent, runner=_FlakyRunner(), archive=archive
            )
            snap = load_skill_snapshot(JSON_SKILL)
            task = bench.tasks_by_split("train")[0]
            receipt = evaluator.evaluate_task(
                skill_dir=JSON_SKILL,
                skill_sha256=snap.sha256,
                task=task,
                trials=2,
            )
            self.assertTrue(receipt.is_flaky)
            self.assertAlmostEqual(receipt.mean_score, 0.75)
            self.assertAlmostEqual(receipt.std_score, 0.25)
            # robust_score = 0.75 - 0.5 * 0.25 = 0.625
            self.assertAlmostEqual(receipt.robust_score, 0.625)

    def test_archive_specialist_protection_and_selector(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            archive = ArchiveStore(Path(tmp) / ".skill-dgm")
            s1 = SkillSnapshot(sha256="a" * 64, name="s", description="d")
            s2 = SkillSnapshot(sha256="b" * 64, name="s", description="d", parent_shas=(s1.sha256,))
            s3 = SkillSnapshot(sha256="c" * 64, name="s", description="d", parent_shas=(s1.sha256,))

            archive.add_node(
                s1,
                EvalSummary(
                    skill_sha256=s1.sha256,
                    split="train",
                    fitness=0.5,
                    mean_task_score=0.5,
                    mean_lift=0.2,
                    per_task_scores={"t1": 0.5, "t2": 0.5},
                ),
                generation=0,
            )
            archive.add_node(
                s2,
                EvalSummary(
                    skill_sha256=s2.sha256,
                    split="train",
                    fitness=0.8,
                    mean_task_score=0.8,
                    mean_lift=0.5,
                    per_task_scores={"t1": 1.0, "t2": 0.6},
                ),
                generation=1,
            )
            # Lower overall fitness, but holds unique best score on t2 -> specialist!
            archive.add_node(
                s3,
                EvalSummary(
                    skill_sha256=s3.sha256,
                    split="train",
                    fitness=0.65,
                    mean_task_score=0.65,
                    mean_lift=0.35,
                    per_task_scores={"t1": 0.3, "t2": 1.0},
                ),
                generation=1,
            )
            specs = archive.specialist_shas()
            self.assertEqual(specs, {s2.sha256, s3.sha256})
            picked = archive.select_parent(rng=random.Random(7))
            self.assertIn(picked.snapshot.sha256, {s1.sha256, s2.sha256, s3.sha256})

    def test_cli_lint_eval_and_tree(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state_dir = str(Path(tmp) / ".skill-dgm")
            self.assertEqual(cli_main(["lint", str(JSON_SKILL), "--bench", str(JSON_BENCH)]), 0)
            self.assertEqual(
                cli_main(["eval", str(JSON_SKILL), "--bench", str(JSON_BENCH), "--state-dir", state_dir]),
                0,
            )
            self.assertEqual(cli_main(["tree", "--state-dir", state_dir]), 0)


if __name__ == "__main__":
    unittest.main()
