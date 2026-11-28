<div align="center">

<img src="./assets/banner.svg" alt="Skill-DGM — Darwin Gödel Machine for Agent Skills" width="96%" />

<p>Start with a Skill and a benchmark. Evaluate each change and export the best snapshot that passes its required tasks.</p>

<p><strong>English</strong> · <a href="./README_ZH.md">简体中文</a></p>

<a href="https://github.com/JoeJiang-927117/Skill-DGM/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/JoeJiang-927117/Skill-DGM/actions/workflows/ci.yml/badge.svg" /></a>
<img alt="Python 3.11+" src="https://img.shields.io/badge/Python-3.11%2B-3776AB" />
<a href="./LICENSE"><img alt="Apache 2.0" src="https://img.shields.io/badge/License-Apache_2.0-238636" /></a>

[Quick start](#quick-start) · [Benchmark results](#benchmark) · [Model providers](#providers) · [Protocol](./SPEC.md)

</div>

Skill-DGM evaluates a package of instructions and helper scripts against a benchmark, recording scores and the reason for each mutation. In the CSV example, the evolver turns date normalization into a tested script, then tries removing sections of the instructions. The archive keeps each accepted snapshot for inspection and export.

<a id="quick-start"></a>

## Quick start

Use Python 3.11+ and a local Linux Docker daemon that can mount the working directory. This example uses the local Mock runner.

```bash
git clone https://github.com/JoeJiang-927117/Skill-DGM.git
cd Skill-DGM
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -e .
docker pull python:3.12-slim
```

```bash
skill=examples/csv-cleaner-skill
bench=examples/csv-cleaner-bench/bench.yaml
state=.skill-dgm/csv-demo

skill-dgm lint "$skill" --bench "$bench"
skill-dgm evolve "$skill" --bench "$bench" --runner mock --generations 4 --state-dir "$state"
skill-dgm tree --state-dir "$state"
skill-dgm report --state-dir "$state" -o evolution-report.svg
skill-dgm export --state-dir "$state" --best -o dist/csv-cleaner-skill
skill-dgm eval dist/csv-cleaner-skill --bench "$bench" --split holdout --state-dir "$state"
```

<a id="benchmark"></a>

## CSV benchmark results

On 2026-11-28 we ran four generations from an empty state directory with the **Mock runner, heuristic mutator and Docker**. The benchmark contains two training tasks and one holdout task. These three snapshots form the lineage of the exported champion.

| Snapshot | Change | Training task score | `SKILL.md` lines |
| --- | --- | ---: | ---: |
| `c185f6a2` | Seed Skill | 0.429 | 15 |
| `eeb7f603` | Added a cleaning script and its test | 1.000 | 18 |
| `fbe0b969` | Pruned a section and exported this champion | 1.000 | 13 |

The champion scored **1.000** on the holdout task. The no-Skill control scored **0.000** on that same task. Repeating the evaluation reproduced the score and reduced the incremental simulated cost from USD 0.012600 to zero. This run measures the local evaluation workflow. Provider quality and pricing require separate measurements.

[Machine-readable run record](./docs/benchmarks/csv-cleaner-mock.json) · [Benchmark definition](./examples/csv-cleaner-bench/bench.yaml)

## Bundled examples

| Example | What It Demonstrates |
| :--- | :--- |
| [`examples/csv-cleaner-skill`](./examples/csv-cleaner-skill) + [`bench.yaml`](./examples/csv-cleaner-bench/bench.yaml) | End-to-end `file_assert` graders, `SCRIPTIFY` script + L1 test synthesis, `must_pass` gate, and empirical `ABLATE` pruning |
| [`examples/json-migrator-skill`](./examples/json-migrator-skill) + [`bench.yaml`](./examples/json-migrator-bench/bench.yaml) | `workspace.fixture_dir` sandboxes and continuous-score structured JSON `command` graders (`0.0 ~ 1.0`) |

<details>
<summary>Resuming experiments, costs and export options</summary>

When running or resuming experiments:

- `--budget` uses cost estimates from returned usage. Zero budget starts no model calls. A single in-flight request (one invocation for an external CLI) can exceed the remaining amount. Cache hits retain historical estimates and add zero new cost. Mock costs are simulated.
- With baselines enabled, `eval --split holdout` runs the no-Skill control on the same held-out tasks. With baselines disabled, Lift is `N/A`. Failed executions are recorded under `failures/` and retried on the next evaluation.
- `evolve` checks model, benchmark and grading inputs before resuming. Use a new `--state-dir` for a different experiment or to re-evaluate a legacy archive without an experiment identity. Legacy archives remain readable and exportable.
- `export --best` requires a snapshot that passed every mandatory task. Use an explicit SHA for diagnostic snapshots. Pass `--overwrite` to replace a nonempty export directory.

</details>

<a id="providers"></a>

## Model providers

Works with **any OpenAI-compatible API** out of the box (zero extra SDK needed; see [`.env.example`](./.env.example)):

```bash
export SKILL_DGM_BASE_URL="https://api.deepseek.com/v1"
# Bind SKILL_DGM_API_KEY in your environment’s secret settings
# Set SKILL_DGM_MODEL to a model ID currently available to your account

# Real multi-turn tool-using agent + real LLMMutator
skill-dgm evolve ./examples/csv-cleaner-skill \
  --bench ./examples/csv-cleaner-bench/bench.yaml \
  --runner openai \
  --mutator llm \
  --generations 10 \
  --budget 2.0 \
  --state-dir .skill-dgm/provider-run

# Claude Code requires a local SKILL_DGM_CLAUDE_IMAGE with the CLI,
# ANTHROPIC_API_KEY and a bench configured with network: allow.
skill-dgm evolve ./examples/csv-cleaner-skill \
  --bench ./path/to/network-enabled-bench.yaml \
  --runner claude-code \
  --mutator llm
```

## 🔍 Comparison

| Dimension | Hand-Crafted `SKILL.md` | Prompt Optimizers (DSPy / TextGrad) | Original DGM (Sakana AI) | **Skill-DGM (Ours)** |
| :--- | :---: | :---: | :---: | :---: |
| **Evolution Unit** | Static manual edits | Single prompt / template | Entire agent codebase | **Standard `SKILL.md` + `scripts/` + `references/`** |
| **Turns Errors into Code (`SCRIPTIFY`)** | Manual | No | Yes (coupled to harness) | **Yes (portable `scripts/` + L1 unit tests)** |
| **Empirical Anti-Bloat (`ABLATE`)** | No | No | No | **Yes (leave-one-out section pruning)** |
| **Negative Memory (Avoids Dead Ends)** | No | Limited | Archive only | **Yes (`MutationEvent` causal ledger)** |
| **Cost Control** | N/A | Full eval per step | Heavy benchmark runs | **6-Stage Funnel + Content-Addressed Cache** |
| **Cross-Agent Portability** | High | Framework-bound | Single harness | **100% Zero-Pollution Standard Skill Export** |
| **Self-Referential Meta-Evolution** | No | No | Yes | Planned for Phase 3 |

---

## 🧬 Architecture (v3)

Everything in Skill-DGM converges into **4 immutable, homoiconic primitives** and a **6-stage cost funnel**:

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

<details>
<summary><strong>Expand: 6-Stage Cost Funnel (L0 → L5)</strong></summary>

```text
L0  Static Format & Ecosystem Linter   (0 USD: frontmatter, description token cap, portability, AST check)
 ↓
L1  Skill Script Self-Tests            (0 USD: runs scripts/tests/ in isolated Docker container)
 ↓
L2  Trigger Routing Screen             (Low cost: target Skill vs companion_skills collision check)
 ↓
L3  Smoke + Parent Failed Tasks        (trials=1: immediate must_pass regression gate)
 ↓
L4  Full Train Statistical Eval        (trials=N: robust_score = mean - 0.5*std, Lift vs No-Skill Baseline)
 ↓
L5  Champion ABLATE + separate holdout evaluation    (Leave-one-out bloat pruning + unseen holdout generalization check)
```

For full JSON/YAML schemas (`bench.yaml`, `Trajectory`, `EvalReceipt`, `MutationEvent`), read **[SPEC.md](./SPEC.md)**.

</details>

## 🧠 Part of the Local-First Agent Stack

Building reliable, auditable AI Agents requires two orthogonal pillars — **Memory** and **Skills**:

| Project | Role in Your Agent Stack | Highlights |
| :--- | :--- | :--- |
| **[ZHIXU (Super-Knowledge-Base)](https://github.com/JoeJiang-927117/Super-Knowledge-Base)** | **Long-Term Knowledge & Grounded Memory** | Drop messy PDFs/Office/MD → auditable local Markdown Wiki + Git version chain + Knowledge Graph + MCP Server for Claude/Cursor. Zero Docker/ES, Apache-2.0. |
| **Skill-DGM** *(this repo)* | **Self-Evolving Procedural Skills** | Turn execution traces and failures into verified, script-backed, zero-pollution `SKILL.md` packages via Darwinian archives & empirical ablation. |

> **Knowledge ([ZHIXU](https://github.com/JoeJiang-927117/Super-Knowledge-Base)) + Self-Evolving Skills (Skill-DGM)** = a completely local, inspectable, Git-versioned foundation for production AI agents.

---

## 🗺️ Roadmap

- [x] **Phase 1 — Core v3 Kernel**: 4 immutable Pydantic primitives, content-addressed cache, L0/L1 funnel gates, Darwinian Archive + specialist protection, No-Skill Baseline Lift, `SCRIPTIFY` & empirical `ABLATE`, SVG `report`, GitHub Actions CI, CLI, and 2 runnable examples.
- [x] **Phase 2a — Real LLM & External CLI Runners**: Zero-SDK `OpenAICompatibleRunner` (OpenAI / DeepSeek / Qwen / Ollama), `LLMMutator` with negative-memory injection, and `ClaudeCodeRunner` stream-json adapter.
- [ ] **Phase 2b — Cold-Start & Dynamic Benchmarks**: Dynamic seed `generators`, `imported_trace` cold-start benchmark converter (`skill-dgm init-bench`), and sandbox side-channel `skill_usage` audit for blackbox CLIs.
- [ ] **Phase 3 — Homoiconic Meta-DGM & Co-Evolution**: Self-referential `skill-evolver` Meta-Skill evolution driven by `roi_gain_per_dollar`, plus saturation-triggered adversarial task co-evolution.

---

## 📄 License

- **Open-Source License**: Licensed under the **[Apache License, Version 2.0](./LICENSE)** — commercial-friendly with an explicit patent grant. Please preserve [LICENSE](./LICENSE) and [NOTICE](./NOTICE) when redistributing or building derivative works.
- **Security Policy**: See [SECURITY.md](./SECURITY.md) for sandbox isolation guidelines and vulnerability reporting.
- **Contributing**: PRs, new Runner adapters, and benchmark Skills are very welcome — see [CONTRIBUTING.md](./CONTRIBUTING.md).

---

## ⭐ Support & Star History

If **Skill-DGM** sparks ideas for self-evolving Agent Skills, consider giving it a **Star ⭐** (and check out **[ZHIXU](https://github.com/JoeJiang-927117/Super-Knowledge-Base)** if you also need a local-first Agentic Knowledge Base)!

<div align="center">
  <a href="https://star-history.com/#JoeJiang-927117/Skill-DGM&Date">
    <img src="https://api.star-history.com/svg?repos=JoeJiang-927117/Skill-DGM&type=Date" alt="Skill-DGM Star History Chart" width="640" />
  </a>
</div>
