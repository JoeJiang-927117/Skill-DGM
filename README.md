# Skill-DGM

**Darwin Gödel Machine for Agent Skills** — An agent-agnostic, self-evolving compiler for standard `SKILL.md` packages.

> Bring the open-ended self-improvement paradigm of the **Darwin Gödel Machine (DGM)** down to the **Agent Skill** layer: evolve `SKILL.md`, `references/`, and `scripts/` through empirical sandboxes, trajectory-grounded mutation, ablation pruning, and lineage archives — then export 100% standard, zero-pollution Skills compatible with Claude Code, Codex, Cursor, Antigravity, and any Agent Skills runtime.

---

## Why Skill-DGM?

Mutating an entire coding agent's codebase (as in original DGM) is expensive, fragile, and tightly coupled to one harness. **Skill-DGM** shifts the unit of evolution to portable **Agent Skills**:

- **Zero-Pollution Standard Format**: All evolution state, lineage graphs, caches, and trajectories live externally in `.skill-dgm/`. Any evolved snapshot exports cleanly as a standard `SKILL.md` directory.
- **Beyond Prompt Optimization**: Skills evolve across 3 progressive-disclosure tiers — `description` routing, `SKILL.md`/`references/` instructions, and deterministic `scripts/` (`SCRIPTIFY` turns error-prone LLM steps into verified code).
- **Anti-Noise & Anti-Bloat by Design**:
  - **No-Skill Baseline & Skill Lift**: Measures net gain over a bare agent instead of raw score.
  - **6-Stage Cost Funnel & Content-Addressed Cache**: Filters bad mutations with zero-token static linters and script self-tests before spending LLM tokens.
  - **Atomic Mutation + Empirical Ablation (`ABLATE`)**: Prevents hitchhiking rule bloat via leave-one-out pruning.
  - **Negative Memory (`MutationEvent`)**: Records failed hypotheses and regressions so the evolver stops repeating dead ends.
- **Homoiconic Meta-Evolution (True DGM)**: The evolver itself is modeled as a standard Meta-Skill (`skill-evolver/SKILL.md`), evaluated by `roi_gain_per_dollar` using the exact same 4 core primitives.

---

## Architecture Overview

```text
┌───────────────────┐     Evaluated on     ┌───────────────────┐
│  1. SkillSnapshot │ ───────────────────▶ │   2. TaskSpec     │
│  (sha256 archive) │                      │ (human/trace/gen) │
│  • Target Skill   │                      │ • Companion Eco   │
│  • Meta-Skill     │                      │ • Train / Holdout │
└─────────┬─────────┘                      └─────────┬─────────┘
          │                                          │
          │ Atomic Mutation                          │ 6-Stage Funnel + Cache
          ▼                                          ▼
┌───────────────────┐    FailureDigest     ┌───────────────────┐
│  4. MutationEvent │ ◀─────────────────── │   3. EvalReceipt  │
│  • Single Hypoth. │                      │ • eval_key cache  │
│  • Diff & Lesson  │                      │ • L1/L2/L3 Trace  │
│  • ROI per Dollar │                      │ • Lift vs Base    │
└───────────────────┘                      └───────────────────┘
```

For full protocol schemas (`bench.yaml`, `Trajectory`, `EvalReceipt`, `MutationEvent`), see [SPEC.md](./SPEC.md).

---

## Quick Start

```bash
# Install in editable mode
pip install -e .

# 1. Lint a standard Skill directory (L0 static + ecosystem checks)
skill-dgm lint ./examples/csv-cleaner-skill

# 2. Run a mock/local evolution smoke loop on the bundled example
skill-dgm evolve ./examples/csv-cleaner-skill \
  --bench ./examples/csv-cleaner-bench/bench.yaml \
  --runner mock \
  --generations 3

# 3. Inspect the Darwinian Archive lineage tree
skill-dgm tree --state-dir .skill-dgm

# 4. Export the best Skill snapshot cleanly
skill-dgm export --state-dir .skill-dgm --best -o ./dist/csv-cleaner-skill
```

---

## Roadmap

- [x] **Phase 1 (Core Kernel)**: 4 immutable Pydantic primitives, content-addressed cache, L0/L1 funnel gates, Darwinian Archive + novelty selector, No-Skill baseline lift, `ABLATE` & mutation engine, CLI, and bundled demo.
- [ ] **Phase 2 (Ecosystem & External Runners)**: L1/L2 CLI adapters (`claude-code`, `codex`), sandbox side-channel `skill_usage` tracking, adaptive multi-trial variance control, dynamic seed `generators`, and `imported_trace` cold-start converter.
- [ ] **Phase 3 (Homoiconic DGM & Co-Evolution)**: Self-referential `skill-evolver` Meta-Skill evolution driven by `roi_gain_per_dollar`, plus saturation-triggered adversarial task co-evolution.

## Examples

- `examples/csv-cleaner-skill` + `examples/csv-cleaner-bench`: Demonstrates `file_assert` graders, `SCRIPTIFY` script synthesis, L1 self-tests, and `ABLATE` section pruning.
- `examples/json-migrator-skill` + `examples/json-migrator-bench`: Demonstrates `workspace.fixture_dir` sandboxes and continuous-score structured JSON `command` graders.

## Contributing

See [CONTRIBUTING.md](./CONTRIBUTING.md) for local setup, test commands, and extension guidelines.

## License

Apache-2.0
