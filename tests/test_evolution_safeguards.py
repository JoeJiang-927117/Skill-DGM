import io
import json
import tempfile
import unittest
from contextlib import redirect_stderr
from pathlib import Path
from unittest.mock import patch

from skill_dgm.archive.store import ArchiveStore
from skill_dgm.cli import main
from skill_dgm.eval.evaluator import Evaluator
from skill_dgm.evolver.engine import EvolutionEngine, HeuristicDemoMutator
from skill_dgm.evolver.llm_mutator import LLMMutator
from skill_dgm.models import BenchConfig
from skill_dgm.report import render_evolution_svg
from skill_dgm.runners.base import MockRunner
from skill_dgm.runners.openai_compat import OpenAICompatibleRunner
from skill_dgm.skill.package import export_skill, load_skill_snapshot

SKILL = Path(__file__).resolve().parents[1] / "examples/csv-cleaner-skill"


class TestEvolutionSafeguards(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name)
        task = {
            "id": "train",
            "prompt": "Inspect input",
            "must_pass": True,
            "workspace": {"files": {"input.txt": "present"}},
            "graders": [{"type": "file_assert", "checks": [{"path": "input.txt"}]}],
        }
        self.bench = BenchConfig(
            name="control", tasks=[task, {**task, "split": "holdout", "id": "audit"}]
        )
        self.store = ArchiveStore(self.root / "state")
        self.runner = MockRunner()
        self.evaluator = Evaluator(self.bench, self.root, self.runner, self.store)
        self.engine = EvolutionEngine(
            bench=self.bench,
            evaluator=self.evaluator,
            archive=self.store,
            mutator=HeuristicDemoMutator(),
        )
        self.snap = load_skill_snapshot(SKILL)

    def test_runtime_failure_with_passing_artifact_is_retried(self):
        self.evaluator.runner = OpenAICompatibleRunner()
        kw = {
            "task": self.bench.tasks[0],
            "trials": 1,
            "skill_dir": SKILL,
            "skill_sha256": self.snap.sha256,
        }
        response = {"choices": [{"message": {"content": "done"}}]}
        with patch(
            "skill_dgm.runners.openai_compat.post_chat_completion",
            side_effect=[TimeoutError("simulated"), response],
        ) as api:
            failed = self.evaluator.evaluate_task(**kw)
            self.assertFalse(failed.runs[0].passed)
            self.assertEqual(failed.runs[0].artifact_score, 1)
            self.assertEqual(failed.robust_score, 0)
            self.assertEqual(
                len(list((self.store.state_dir / "failures").glob("*.json"))), 1
            )
            self.assertFalse(self.evaluator.evaluate_task(**kw).from_cache)
            self.assertTrue(self.evaluator.evaluate_task(**kw).from_cache)
            self.assertEqual(api.call_count, 2)

    def test_holdout_control_and_cached_cost(self):
        with patch.object(self.runner, "run_task", wraps=self.runner.run_task) as run:
            cold = self.evaluator.evaluate_skill(
                skill_dir=SKILL, snapshot=self.snap, split="holdout"
            )
            self.assertEqual(
                [
                    (c.kwargs["task"].id, c.kwargs["skill_dir"] is None)
                    for c in run.call_args_list
                ],
                [("audit", True), ("audit", False)],
            )
            self.assertEqual(cold.mean_lift, 0)
            self.assertGreater(cold.total_cost_usd, 0)
            warm = self.evaluator.evaluate_skill(
                skill_dir=SKILL, snapshot=self.snap, split="holdout"
            )
            self.assertEqual(warm.total_cost_usd, 0)
            self.assertGreater(warm.receipts[0].total_cost_usd, 0)
            self.assertEqual(run.call_count, 2)
            self.bench.evaluation.run_no_skill_baseline = False
            unmeasured = self.evaluator.evaluate_skill(
                skill_dir=SKILL, snapshot=self.snap, split="holdout"
            )
            self.assertIsNone(unmeasured.mean_lift)
            self.assertIsNone(unmeasured.receipts[0].lift_vs_baseline)

    def test_budget_before_seed_and_between_model_requests(self):
        self.evaluator.runner = OpenAICompatibleRunner(input_cost_per_1m=1)
        response = {
            "choices": [
                {
                    "message": {
                        "tool_calls": [
                            {
                                "id": "call",
                                "function": {"name": "list_files", "arguments": "{}"},
                            }
                        ]
                    }
                }
            ],
            "usage": {"prompt_tokens": 1000},
        }
        with patch(
            "skill_dgm.runners.openai_compat.post_chat_completion",
            return_value=response,
        ) as api:
            self.engine.run(seed_skill_dir=SKILL, budget_usd=0)
            api.assert_not_called()
            self.engine.run(seed_skill_dir=SKILL, budget_usd=0.001)
            api.assert_called_once()
        self.assertTrue(self.engine.budget_exhausted)
        self.assertAlmostEqual(self.engine.last_cost_usd, 0.001)
        records = (self.store.state_dir / "costs.jsonl").read_text().splitlines()
        self.assertEqual([json.loads(r)["cost_usd"] for r in records], [0.001])

    def test_seed_cost_in_report_after_warm_resume(self):
        self.engine.run(seed_skill_dir=SKILL, generations=0)
        initial_cost = self.engine.last_cost_usd
        self.assertGreater(initial_cost, 0)
        self.engine.run(seed_skill_dir=SKILL, generations=0)
        self.assertEqual(self.engine.last_cost_usd, 0)
        self.assertIn(f"${initial_cost:.4f}", render_evolution_svg(self.store))

    def test_mutator_usage_recorded_even_without_a_proposal(self):
        self.bench.tasks[0].graders[0].checks[0].exists = False
        self.engine.initialize(SKILL)
        self.engine.mutator = LLMMutator(input_cost_per_1m=1)
        response = {
            "choices": [{"message": {"content": "{}"}}],
            "usage": {"prompt_tokens": 1000},
        }
        with (
            patch(
                "skill_dgm.evolver.llm_mutator.post_chat_completion",
                return_value=response,
            ) as api,
            patch.object(self.engine, "run_ablation", return_value=None),
        ):
            self.engine.run(seed_skill_dir=SKILL, generations=1)
        api.assert_called_once()
        self.assertAlmostEqual(self.engine.last_cost_usd, 0.001)

    def test_export_rolls_back_failed_publication(self):
        dst = self.root / "out"
        dst.mkdir()
        (dst / "keep").write_text("original")
        rename = Path.rename

        def fail_publication(path, target):
            if path.name == "new" and target == dst:
                raise OSError("failed to publish")
            return rename(path, target)

        with (
            patch.object(Path, "rename", fail_publication),
            self.assertRaisesRegex(OSError, "failed to publish"),
        ):
            export_skill(SKILL, dst, self.snap.sha256, overwrite=True)
        self.assertEqual((dst / "keep").read_text(), "original")

    def test_experiment_mismatch_and_legacy_archive(self):
        self.engine.initialize(SKILL)
        self.runner.model_name = "different"
        with self.assertRaisesRegex(ValueError, "Experiment inputs differ"):
            self.engine.initialize(SKILL)
        self.runner.model_name = MockRunner.model_name
        self.bench.tasks[0].graders[0].checks[0].exists = False
        with self.assertRaisesRegex(ValueError, "Experiment inputs differ"):
            self.engine.initialize(SKILL)
        (self.store.state_dir / "experiment.json").unlink()
        with self.assertRaisesRegex(ValueError, "Legacy archive"):
            self.engine.initialize(SKILL)
        self.assertEqual(len(self.store.load_nodes()), 1)

    def test_nested_state_excludes_ledger_but_tracks_grader(self):
        self.bench.tasks[0].graders[0].type = "command"
        grader = self.root / "grade.py"
        grader.write_text("print(1)")
        before = self.evaluator.experiment_fingerprint()
        (self.store.state_dir / "costs.jsonl").write_text("{}\n")
        self.assertEqual(before, self.evaluator.experiment_fingerprint())
        grader.write_text("print(0)")
        self.assertNotEqual(before, self.evaluator.experiment_fingerprint())

    def test_best_requires_all_mandatory_tasks_but_sha_is_exportable(self):
        self.bench.tasks[0].graders[0].checks[0].exists = False
        self.engine.initialize(SKILL)
        dst = self.root / "out"
        args = ["export", "--state-dir", str(self.store.state_dir), "-o", str(dst)]
        with redirect_stderr(io.StringIO()) as err:
            self.assertEqual(main([*args, "--best"]), 1)
        self.assertIn("train", err.getvalue())
        self.assertFalse(dst.exists())
        self.assertEqual(main([*args, "--sha", self.snap.sha256]), 0)
        self.assertTrue((dst / "SKILL.md").is_file())

    def test_export_preserves_destination_on_failure(self):
        dst = self.root / "out"
        dst.mkdir()
        marker = dst / "keep"
        marker.write_text("original")
        with self.assertRaisesRegex(ValueError, "empty destination"):
            export_skill(SKILL, dst, self.snap.sha256)
        with self.assertRaisesRegex(ValueError, "integrity"):
            export_skill(SKILL, dst, "wrong", overwrite=True)
        with (
            patch(
                "skill_dgm.skill.package.copy_skill_clean",
                side_effect=OSError("disk full"),
            ),
            self.assertRaises(OSError),
        ):
            export_skill(SKILL, dst, self.snap.sha256, overwrite=True)
        self.assertEqual(marker.read_text(), "original")
        for target in (SKILL, SKILL.parent, SKILL / "nested"):
            with self.assertRaisesRegex(ValueError, "overlap"):
                export_skill(SKILL, target, self.snap.sha256, overwrite=True)
        export_skill(SKILL, dst, self.snap.sha256, overwrite=True)
        self.assertFalse(marker.exists())
        self.assertEqual(load_skill_snapshot(dst).sha256, self.snap.sha256)
