# Contributing to Skill-DGM

Thanks for your interest in contributing to **Skill-DGM**! This guide covers local setup, code conventions, and how to extend Runners, Graders, or Example Benchmarks.

## Local Setup

Skill scripts and script self-tests require a local Linux Docker daemon with access to the task directories.

```bash
git clone https://github.com/JoeJiang-927117/Skill-DGM.git
cd Skill-DGM
pip install -e ".[dev]"
docker pull python:3.12-slim
```

Run the test suite (works with either `pytest` or stdlib `unittest`):

```bash
# Using unittest (zero extra dev dependencies)
PYTHONPATH=src python -m unittest discover -s tests -v

# Or using pytest
pytest -v
```

## Architecture Boundaries

Before submitting changes, please keep these v3 invariants in mind (see [SPEC.md](./SPEC.md)):

1. **Zero Pollution of Standard Skills**: Never store `.skill-dgm` metadata, caches, or evolution artifacts inside a target Skill directory. All state belongs in the external `--state-dir`.
2. **Holdout Isolation**: `Evolver` and `Diagnoser` must never inspect tasks with `split: holdout`.
3. **Four Immutable Core Primitives**: Keep changes aligned with `SkillSnapshot`, `TaskSpec`/`BenchConfig`, `EvalReceipt`, and `MutationEvent` in `src/skill_dgm/models.py`.

## Common Contribution Areas

- **New Runner Adapters** (`src/skill_dgm/runners/`): Subclass `AgentRunner`, declare your `observability_level` (`L1_BLACKBOX`, `L2_TOOLS`, or `L3_FULL`), and return a normalized `Trajectory`.
- **New Example Skills & Benchmarks** (`examples/`): Include both `train` and `holdout` tasks, a `must_pass: true` regression guard, and deterministic `file_assert` or structured JSON `command` graders.
- **Linter & Funnel Rules** (`src/skill_dgm/skill/linter.py`): Add portability or safety checks that catch broken mutations at L0/L1 before spending LLM tokens.

## Pull Request Checklist

- [ ] All unit and end-to-end tests pass locally.
- [ ] New example Skills pass `skill-dgm lint <skill_dir>`.
- [ ] Commit messages follow Conventional Commits (`feat:`, `fix:`, `docs:`, `test:`).
