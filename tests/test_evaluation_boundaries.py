"""Regression checks for evaluation identity, split selection and sandbox enforcement."""

import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from skill_dgm.archive.store import ArchiveStore
from skill_dgm.eval.evaluator import Evaluator
from skill_dgm.models import BenchConfig, SkillSnapshot
from skill_dgm.runners.base import MockRunner
from skill_dgm.sandbox import SandboxError, run_isolated
from skill_dgm.skill.linter import run_script_self_tests


class EvaluationBoundaries(unittest.TestCase):
    def test_baseline_uses_receipt_identity(self):
        bench = BenchConfig(name="baseline", tasks=[{"id": "same", "prompt": "first"}])
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            archive = ArchiveStore(root)
            # A legacy score cannot identify its model or task definition.
            archive.save_baseline({"same": -42.0})
            runner = MockRunner()
            evaluator = Evaluator(bench, root, runner, archive)
            with patch.object(runner, "run_task", wraps=runner.run_task) as run:
                first = evaluator.ensure_baseline()
                self.assertNotEqual(first["same"], -42.0)
                self.assertEqual(first, evaluator.ensure_baseline())
                self.assertEqual(run.call_count, 1)
                runner.model_name = "new-model"
                evaluator.ensure_baseline()
                bench.tasks[0].prompt = "revised"
                evaluator.ensure_baseline()
                self.assertEqual(run.call_count, 3)

    def test_external_grader_change_invalidates_receipt(self):
        bench = BenchConfig(
            name="external",
            tasks=[
                {
                    "id": "same",
                    "prompt": "grade",
                    "graders": [{"type": "command", "run": 'sh "$BENCH_DIR/grade.sh"'}],
                }
            ],
        )
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bench_dir = root / "bench"
            bench_dir.mkdir()
            grader = bench_dir / "grade.sh"
            grader.write_text("exit 0")
            evaluator = Evaluator(
                bench, bench_dir, MockRunner(), ArchiveStore(root / "state")
            )
            self.assertEqual(evaluator.ensure_baseline()["same"], 1.0)
            grader.write_text("exit 1")
            self.assertEqual(evaluator.ensure_baseline()["same"], 0.0)

    def test_missing_docker_aborts_execution(self):
        with (
            tempfile.TemporaryDirectory() as tmp,
            patch("skill_dgm.sandbox._run_client", side_effect=FileNotFoundError),
            self.assertRaisesRegex(SandboxError, "requires a local Linux Docker"),
        ):
            run_isolated(["true"], workspace=Path(tmp), timeout=5)

    def test_holdout_uses_its_own_trigger_cases(self):
        bench = BenchConfig(
            name="routing",
            trigger={
                "cases": [
                    {
                        "id": "train",
                        "split": "train",
                        "prompt": "csv",
                        "expected": "trigger",
                    },
                    {
                        "id": "holdout",
                        "split": "holdout",
                        "prompt": "csv",
                        "expected": "ignore",
                    },
                ]
            },
        )
        snap = SkillSnapshot(name="csv", description="csv", sha256="a" * 64)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            evaluator = Evaluator(bench, root, MockRunner(), ArchiveStore(root))
            for split, expected in [("train", 1), ("smoke", 1), ("holdout", 0)]:
                result = evaluator.evaluate_skill(
                    skill_dir=root, snapshot=snap, split=split
                )
                self.assertEqual(result.trigger_score, expected)
            bench.trigger.cases.pop()
            result = evaluator.evaluate_skill(
                skill_dir=root, snapshot=snap, split="holdout"
            )
            self.assertIsNone(result.trigger_score)

    def test_unimplemented_judge_is_rejected_during_bench_loading(self):
        with self.assertRaisesRegex(
            ValueError, "soft-task: llm_judge is not implemented"
        ):
            BenchConfig(
                name="judge",
                tasks=[
                    {
                        "id": "soft-task",
                        "prompt": "review",
                        "graders": [{"type": "llm_judge"}],
                    }
                ],
            )

    def test_docker_workspace_and_l1(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            work = root / "work"
            work.mkdir()
            skill = root / "skill"
            tests = skill / "scripts" / "tests"
            tests.mkdir(parents=True)
            (tests / "test_runtime.py").write_text(
                "import os, unittest\nfrom pathlib import Path\n"
                "class Runtime(unittest.TestCase):\n"
                "    def test_mount(self):\n"
                "        self.assertTrue(os.statvfs('/skill').f_flag & os.ST_RDONLY)\n"
                "        self.assertNotIn('SKILL_DGM_TEST_SENTINEL', os.environ)\n"
                "        self.assertEqual(os.listdir('/sys/class/net'), ['lo'])\n"
            )
            with patch.dict(os.environ, {"SKILL_DGM_TEST_SENTINEL": "local-only"}):
                ok, output = run_script_self_tests(skill)
            self.assertTrue(ok, output)
            self.assertIn("Ran 1 test", output)
            proc = run_isolated(
                ["sh", "-ec", "pwd > location"], workspace=work, timeout=15
            )
            proc.check_returncode()
            self.assertEqual((work / "location").read_text(), "/work\n")
            with self.assertRaisesRegex(SandboxError, "Unsupported workspace entry"):
                run_isolated(
                    ["ln", "-s", "location", "linked"], workspace=work, timeout=15
                )
