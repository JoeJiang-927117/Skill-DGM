"""Command-line interface for Skill-DGM."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from skill_dgm.sandbox import SandboxError
from skill_dgm.archive.store import ArchiveStore
from skill_dgm.eval.evaluator import Evaluator
from skill_dgm.evolver.engine import EvolutionEngine, HeuristicDemoMutator, Mutator
from skill_dgm.evolver.llm_mutator import LLMMutator
from skill_dgm.models import BenchConfig
from skill_dgm.report import write_report
from skill_dgm.runners.base import AgentRunner, MockRunner
from skill_dgm.runners.cli_adapters import ClaudeCodeRunner
from skill_dgm.runners.openai_compat import OpenAICompatibleRunner
from skill_dgm.skill.linter import lint_skill, run_script_self_tests
from skill_dgm.skill.package import export_skill, load_skill_snapshot


def _build_runner(args: argparse.Namespace) -> AgentRunner:
    name = getattr(args, "runner", "mock")
    if name == "mock":
        return MockRunner()
    if name == "openai":
        return OpenAICompatibleRunner(
            base_url=getattr(args, "base_url", None),
            model=getattr(args, "model", None),
        )
    if name == "claude-code":
        return ClaudeCodeRunner(model=getattr(args, "model", None) or "claude-sonnet-4-6")
    raise SystemExit(f"Unsupported runner '{name}'. Choose from: mock, openai, claude-code.")


def _build_mutator(args: argparse.Namespace) -> Mutator:
    mut_name = getattr(args, "mutator", "auto")
    if mut_name == "auto":
        mut_name = "heuristic" if getattr(args, "runner", "mock") == "mock" else "llm"
    if mut_name == "heuristic":
        return HeuristicDemoMutator()
    if mut_name == "llm":
        return LLMMutator(
            base_url=getattr(args, "base_url", None),
            model=getattr(args, "mutator_model", None) or getattr(args, "model", None),
        )
    raise SystemExit(f"Unsupported mutator '{mut_name}'. Choose from: auto, heuristic, llm.")


def _cmd_lint(args: argparse.Namespace) -> int:
    skill_dir = Path(args.skill_dir).resolve()
    eco = BenchConfig.from_yaml(Path(args.bench)).ecosystem if args.bench else None
    report = lint_skill(skill_dir, eco)
    print(f"[L0 Lint] {'PASS' if report.passed else 'FAIL'} — {skill_dir.name}")
    for err in report.errors:
        print(f"  ERROR: {err}")
    for warn in report.warnings:
        print(f"  WARN:  {warn}")

    l1_ok, l1_out = run_script_self_tests(skill_dir)
    print(
        f"[L1 Script Tests] {'PASS' if l1_ok else 'FAIL'} — "
        f"{l1_out.splitlines()[-1] if l1_out else ''}"
    )
    return 0 if (report.passed and l1_ok) else 1


def _cmd_eval(args: argparse.Namespace) -> int:
    skill_dir = Path(args.skill_dir).resolve()
    bench_path = Path(args.bench).resolve()
    bench = BenchConfig.from_yaml(bench_path)
    archive = ArchiveStore(Path(args.state_dir).resolve())
    runner = _build_runner(args)
    evaluator = Evaluator(bench=bench, bench_dir=bench_path.parent, runner=runner, archive=archive)
    snap = load_skill_snapshot(skill_dir)
    summary = evaluator.evaluate_skill(skill_dir=skill_dir, snapshot=snap, split=args.split)

    trigger = "N/A" if summary.trigger_score is None else f"{summary.trigger_score:.4f}"
    lift = "N/A" if summary.mean_lift is None else f"{summary.mean_lift:+.4f}"
    print(f"Skill: {snap.name} ({snap.sha256[:8]}) | split={summary.split} | runner={runner.adapter_name}")
    print(
        f"Fitness={summary.fitness:.4f} | Task={summary.mean_task_score:.4f} | "
        f"Lift={lift} | Trigger={trigger} | "
        f"MustPass={'OK' if summary.must_pass_ok else 'FAIL'} | NewCostUSD={summary.total_cost_usd:.6f}"
    )
    for tid, sc in summary.per_task_scores.items():
        print(f"  - {tid}: {sc:.3f}")
    return 0


def _cmd_evolve(args: argparse.Namespace) -> int:
    skill_dir = Path(args.skill_dir).resolve()
    bench_path = Path(args.bench).resolve()
    bench = BenchConfig.from_yaml(bench_path)
    archive = ArchiveStore(Path(args.state_dir).resolve())
    runner = _build_runner(args)
    mutator = _build_mutator(args)

    evaluator = Evaluator(bench=bench, bench_dir=bench_path.parent, runner=runner, archive=archive)
    engine = EvolutionEngine(
        bench=bench,
        evaluator=evaluator,
        archive=archive,
        mutator=mutator,
    )
    engine.run(
        seed_skill_dir=skill_dir,
        generations=args.generations,
        budget_usd=args.budget,
    )
    print(f"New estimated cost: ${engine.last_cost_usd:.6f}")
    if engine.budget_exhausted:
        print("Budget exhausted; stopped before the next call.")
    print("\n=== Skill-DGM Lineage Archive ===")
    print(archive.render_tree())
    return 0


def _cmd_tree(args: argparse.Namespace) -> int:
    archive = ArchiveStore(Path(args.state_dir).resolve())
    print(archive.render_tree())
    return 0


def _cmd_report(args: argparse.Namespace) -> int:
    archive = ArchiveStore(Path(args.state_dir).resolve())
    out = write_report(archive, Path(args.output).resolve())
    print(f"Wrote SVG evolution report -> {out}")
    return 0


def _cmd_export(args: argparse.Namespace) -> int:
    archive = ArchiveStore(Path(args.state_dir).resolve())
    node = archive.best_node() if args.best else archive.get_node(args.sha)
    if node is None:
        if args.best and archive.load_nodes():
            failures = sorted({t for n in archive.load_nodes() for t in n.failed_must_pass})
            detail = ", ".join(failures) or "task names unavailable in legacy archive"
            print(f"No snapshot passed all required tasks. Failed tasks: {detail}", file=sys.stderr)
            return 1
        print("Error: target snapshot not found in archive.", file=sys.stderr)
        return 1
    src = archive.snapshot_path(node.snapshot.sha256)
    dst = Path(args.output)
    target = dst.resolve()
    if archive.state_dir.is_relative_to(target) or any(target.is_relative_to(p) for p in
            (archive.snapshots_dir, archive.cache_dir, archive.state_dir / "failures")):
        raise ValueError("Export destination overlaps archive storage.")
    export_skill(src, dst, node.snapshot.sha256, overwrite=args.overwrite)
    print(
        f"Exported clean standard Skill '{node.snapshot.name}' ({node.snapshot.sha256[:8]}, "
        f"fitness={node.fitness:.4f}) -> {dst}"
    )
    return 0


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="skill-dgm",
        description="Darwin Gödel Machine for Agent Skills (v3 kernel).",
    )
    sub = parser.add_subparsers(dest="command", required=True)

    p_lint = sub.add_parser("lint", help="Run L0 static linter & L1 script self-tests.")
    p_lint.add_argument("skill_dir", help="Path to a standard Skill directory.")
    p_lint.add_argument("--bench", default=None, help="Optional bench.yaml for ecosystem caps.")
    p_lint.set_defaults(func=_cmd_lint)

    p_eval = sub.add_parser("eval", help="Evaluate a Skill against a bench.yaml.")
    p_eval.add_argument("skill_dir")
    p_eval.add_argument("--bench", required=True)
    p_eval.add_argument("--split", choices=["smoke", "train", "holdout"], default="train")
    p_eval.add_argument("--runner", choices=["mock", "openai", "claude-code"], default="mock")
    p_eval.add_argument("--base-url", default=None)
    p_eval.add_argument("--model", default=None)
    p_eval.add_argument("--state-dir", default=".skill-dgm")
    p_eval.set_defaults(func=_cmd_eval)

    p_evolve = sub.add_parser("evolve", help="Run Darwinian evolution loop on a Skill.")
    p_evolve.add_argument("skill_dir")
    p_evolve.add_argument("--bench", required=True)
    p_evolve.add_argument("--runner", choices=["mock", "openai", "claude-code"], default="mock")
    p_evolve.add_argument("--mutator", choices=["auto", "heuristic", "llm"], default="auto")
    p_evolve.add_argument("--base-url", default=None)
    p_evolve.add_argument("--model", default=None)
    p_evolve.add_argument("--mutator-model", default=None)
    p_evolve.add_argument("--generations", type=int, default=4)
    p_evolve.add_argument("--budget", type=float, default=5.0)
    p_evolve.add_argument("--state-dir", default=".skill-dgm")
    p_evolve.set_defaults(func=_cmd_evolve)

    p_tree = sub.add_parser("tree", help="Display the Darwinian Archive lineage tree.")
    p_tree.add_argument("--state-dir", default=".skill-dgm")
    p_tree.set_defaults(func=_cmd_tree)

    p_report = sub.add_parser("report", help="Generate an SVG evolution curve report.")
    p_report.add_argument("--state-dir", default=".skill-dgm")
    p_report.add_argument("-o", "--output", default="evolution-report.svg")
    p_report.set_defaults(func=_cmd_report)

    p_export = sub.add_parser("export", help="Export a clean standard Skill snapshot.")
    p_export.add_argument("--state-dir", default=".skill-dgm")
    group = p_export.add_mutually_exclusive_group(required=True)
    group.add_argument("--best", action="store_true", help="Export highest-fitness eligible node.")
    group.add_argument("--sha", help="Export a specific snapshot SHA-256.")
    p_export.add_argument("-o", "--output", required=True, help="Output directory.")
    p_export.add_argument("--overwrite", action="store_true", help="Replace an existing export after verification.")
    p_export.set_defaults(func=_cmd_export)

    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args))
    except (SandboxError, ValueError, OSError) as exc:
        print(f"Error: {exc}", file=sys.stderr)
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
