"""Unit & end-to-end tests for Skill-DGM v3 core kernel."""

from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from skill_dgm.archive.store import ArchiveStore
from skill_dgm.cli import main as cli_main
from skill_dgm.eval.evaluator import Evaluator
from skill_dgm.evolver.engine import EvolutionEngine, HeuristicDemoMutator, MutationProposal, Mutator
from skill_dgm.models import (
    BenchConfig,
    EcosystemConfig,
    FailureDigest,
    MutationDiagnosis,
    MutationOperator,
    SkillSnapshot,
)
from skill_dgm.runners.base import MockRunner
from skill_dgm.skill.linter import lint_skill, run_script_self_tests
from skill_dgm.skill.package import compute_skill_sha256, copy_skill_clean, load_skill_snapshot

REPO_ROOT = Path(__file__).resolve().parents[1]
DEMO_SKILL = REPO_ROOT / "examples" / "csv-cleaner-skill"
DEMO_BENCH = REPO_ROOT / "examples" / "csv-cleaner-bench" / "bench.yaml"


class _BreakingMutator(Mutator):
    """Intentionally breaks BOM stripping to verify must_pass regression gate + negative memory."""

    def propose(
        self,
        *,
        parent_dir: Path,
        candidate_dir: Path,
        parent_snapshot: SkillSnapshot,
        digests: list[FailureDigest],
        negative_lessons: list[str],
    ) -> MutationProposal | None:
        (candidate_dir / "SKILL.md").write_text(
            "---\nname: csv-cleaner\ndescription: Clean CSV files.\n---\n\n"
            "## Broken\nJust copy raw.csv without handling encoding.\n",
            encoding="utf-8",
        )
        return MutationProposal(
            operator=MutationOperator.PATCH_DOC,
            blast_radius="single_section",
            diagnosis=MutationDiagnosis(
                target_tasks=["normalize-dates-and-nulls"],
                root_cause="Test regression.",
                hypothesis="Remove BOM instruction.",
            ),
        )


class TestSkillDGM(unittest.TestCase):
    def test_l0_linter_catches_bad_skills(self) -> None:
        self.assertTrue(lint_skill(DEMO_SKILL).passed)

        with tempfile.TemporaryDirectory() as tmp:
            bad_dir = Path(tmp) / "bad-skill"
            bad_dir.mkdir()
            # Description too long + hardcoded Windows user path + bad python script
            (bad_dir / "SKILL.md").write_text(
                "---\nname: bad\ndescription: " + ("word " * 120) + "\n---\n\n"
                "Read C:\\Users\\alice\\secret.txt\n",
                encoding="utf-8",
            )
            (bad_dir / "scripts").mkdir()
            (bad_dir / "scripts" / "broken.py").write_text("def oops(:\n", encoding="utf-8")

            report = lint_skill(bad_dir, EcosystemConfig(max_description_tokens=40))
            self.assertFalse(report.passed)
            joined = " ".join(report.errors)
            self.assertIn("Description too long", joined)
            self.assertIn("absolute paths", joined)
            self.assertIn("Python syntax error", joined)

    def test_content_addressed_hash_and_cache(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            copy_dir = tmp_path / "copy"
            copy_skill_clean(DEMO_SKILL, copy_dir)
            self.assertEqual(compute_skill_sha256(DEMO_SKILL), compute_skill_sha256(copy_dir))

            bench = BenchConfig.from_yaml(DEMO_BENCH)
            archive = ArchiveStore(tmp_path / ".skill-dgm")
            evaluator = Evaluator(
                bench=bench, bench_dir=DEMO_BENCH.parent, runner=MockRunner(), archive=archive
            )
            snap = load_skill_snapshot(DEMO_SKILL)
            first = evaluator.evaluate_skill(skill_dir=DEMO_SKILL, snapshot=snap, split="train")
            second = evaluator.evaluate_skill(skill_dir=DEMO_SKILL, snapshot=snap, split="train")
            self.assertTrue(all(not r.from_cache for r in first.receipts))
            self.assertTrue(all(r.from_cache for r in second.receipts))

    def test_regression_gate_and_negative_memory(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            bench = BenchConfig.from_yaml(DEMO_BENCH)
            archive = ArchiveStore(tmp_path / ".skill-dgm")
            evaluator = Evaluator(
                bench=bench, bench_dir=DEMO_BENCH.parent, runner=MockRunner(), archive=archive
            )
            engine = EvolutionEngine(
                bench=bench,
                evaluator=evaluator,
                archive=archive,
                mutator=_BreakingMutator(),
            )
            root = engine.initialize(DEMO_SKILL)
            events = engine.run(seed_skill_dir=DEMO_SKILL, generations=1)
            self.assertEqual(len(events), 1)
            self.assertEqual(events[0].outcome.verdict, "rejected_regression")
            lessons = archive.get_negative_lessons(root.snapshot.sha256)
            self.assertTrue(any("must_pass" in msg for msg in lessons))

    def test_end_to_end_scriptify_ablate_and_holdout(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            tmp_path = Path(tmp)
            state_dir = tmp_path / ".skill-dgm"
            export_dir = tmp_path / "exported-skill"

            rc = cli_main(
                [
                    "evolve",
                    str(DEMO_SKILL),
                    "--bench",
                    str(DEMO_BENCH),
                    "--runner",
                    "mock",
                    "--generations",
                    "4",
                    "--state-dir",
                    str(state_dir),
                ]
            )
            self.assertEqual(rc, 0)

            archive = ArchiveStore(state_dir)
            nodes = archive.load_nodes()
            self.assertGreaterEqual(len(nodes), 3)

            best = archive.best_node()
            self.assertIsNotNone(best)
            assert best is not None
            self.assertAlmostEqual(best.mean_task_score, 1.0)
            self.assertGreater(best.mean_lift, 0.4)
            self.assertEqual(best.snapshot.stats.script_count, 2)  # script + L1 test

            # Verify empirical ABLATE removed the verbose fluff section
            best_dir = archive.snapshot_path(best.snapshot.sha256)
            best_text = (best_dir / "SKILL.md").read_text(encoding="utf-8")
            self.assertNotIn("Verbose Background Notes", best_text)

            # Verify L1 script tests pass on best snapshot
            l1_ok, _ = run_script_self_tests(best_dir)
            self.assertTrue(l1_ok)

            # Verify zero-pollution export & Hold-out generalization
            rc_export = cli_main(
                ["export", "--state-dir", str(state_dir), "--best", "-o", str(export_dir)]
            )
            self.assertEqual(rc_export, 0)
            self.assertFalse((export_dir / ".skill-dgm").exists())

            bench = BenchConfig.from_yaml(DEMO_BENCH)
            evaluator = Evaluator(
                bench=bench, bench_dir=DEMO_BENCH.parent, runner=MockRunner(), archive=archive
            )
            holdout = evaluator.evaluate_skill(
                skill_dir=export_dir, snapshot=load_skill_snapshot(export_dir), split="holdout"
            )
            self.assertAlmostEqual(holdout.mean_task_score, 1.0)


if __name__ == "__main__":
    unittest.main()
