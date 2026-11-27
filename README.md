<div align="center">

<img src="./assets/banner.svg" alt="Skill-DGM — Darwin Gödel Machine for Agent Skills" width="96%" />

<br />

<p>
  <strong>Stop hand-tuning fragile <code>SKILL.md</code> prompts. Turn real execution failures into self-evolving, script-backed, empirically pruned Agent Skills — compatible with Claude Code, Codex, Cursor, Antigravity &amp; any Agent Skills runtime.</strong>
</p>

<p>
  <strong>English</strong> | <a href="./README_ZH.md">简体中文</a>
</p>

<p>
  <a href="#-30-second-quick-start">
    <img alt="Quick Start" src="https://img.shields.io/badge/⚡_30s_Quick_Start-Try_Local_Evolution-059669?style=for-the-badge" />
  </a>
  &nbsp;
  <a href="./SPEC.md">
    <img alt="v3 Architecture SPEC" src="https://img.shields.io/badge/📖_v3_Protocol_SPEC-4_Homoiconic_Primitives-2563EB?style=for-the-badge" />
  </a>
  &nbsp;
  <a href="https://github.com/JoeJiang-927117/Super-Knowledge-Base">
    <img alt="Companion: ZHIXU Knowledge Base" src="https://img.shields.io/badge/🧠_Companion_Project-ZHIXU_Agentic_Wiki-7C3AED?style=for-the-badge" />
  </a>
</p>

<p>
  <a href="#why-skill-dgm">Why Skill-DGM</a> ·
  <a href="#-live-evolution-in-2-seconds">Live Output</a> ·
  <a href="#-comparison">Comparison</a> ·
  <a href="#-architecture-v3">Architecture</a> ·
  <a href="#-30-second-quick-start">Quick Start</a> ·
  <a href="#-part-of-the-local-first-agent-stack">Ecosystem (ZHIXU)</a> ·
  <a href="#-license">Apache-2.0 License</a>
</p>

<p>
  <a href="https://github.com/JoeJiang-927117/Skill-DGM/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/JoeJiang-927117/Skill-DGM/actions/workflows/ci.yml/badge.svg" /></a>
  <a href="./LICENSE"><img alt="License: Apache-2.0" src="https://img.shields.io/badge/License-Apache--2.0-2563EB?style=flat-square" /></a>
  <a href="https://github.com/JoeJiang-927117/Skill-DGM/releases/latest"><img alt="Release" src="https://img.shields.io/badge/Release-v0.1.0-059669?style=flat-square" /></a>
  <img alt="Python 3.11+" src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white" />
  <img alt="Standard SKILL.md" src="https://img.shields.io/badge/Format-Standard_SKILL.md-0EA5E9?style=flat-square" />
  <img alt="Compatible Runtimes" src="https://img.shields.io/badge/Compatible-Claude_Code_%7C_Codex_%7C_Cursor_%7C_Antigravity-4F46E5?style=flat-square" />
  <img alt="Zero Pollution" src="https://img.shields.io/badge/Export-Zero--Pollution_Clean_Skill-10B981?style=flat-square" />
  <a href="https://github.com/JoeJiang-927117/Skill-DGM/stargazers"><img alt="GitHub Stars" src="https://img.shields.io/github/stars/JoeJiang-927117/Skill-DGM?style=flat-square&color=F59E0B" /></a>
</p>

</div>

---

## Why Skill-DGM?

The **Darwin Gödel Machine (DGM)** proved that AI agents can recursively self-improve through open-ended evolutionary archives and empirical validation. Yet mutating an entire coding agent's codebase is **slow, brittle, expensive, and locked to one runtime**.

Meanwhile, modern coding agents (Claude Code, Codex, Cursor, Antigravity, OpenClaw) have converged on portable **Agent Skills (`SKILL.md` + `scripts/` + `references/`)** — but today those skills are still **static Markdown files** that rot, bloat with ad-hoc rules, and never learn from failures.

**Skill-DGM bridges both worlds** by making the standard **Skill package** the unit of Darwinian self-evolution:

- **Beyond Prompt Optimization (`SCRIPTIFY`)**: Instead of stuffing endless prompt rules into `SKILL.md`, Skill-DGM distills repeated failure traces into deterministic Python/Bash `scripts/` backed by zero-token L1 unit tests.
- **Empirical Anti-Bloat (`ABLATE`)**: Every champion Skill undergoes **leave-one-out section ablation** — any "hitchhiking" prose whose removal preserves task accuracy is permanently pruned.
- **Anti-Noise & Anti-Gaming**: Measures **Skill Lift over a No-Skill Baseline**, enforces `must_pass` regression gates, penalizes multi-trial variance, and keeps `holdout` tasks strictly invisible to the evolver.
- **Zero-Pollution Standard Export**: All archives, lineage trees, caches, and negative-memory ledgers live externally in `.skill-dgm/`. Export any evolved snapshot as a 100% clean, portable `SKILL.md` directory.
- **Homoiconic Meta-Evolution (True DGM)**: Phase 3 plans to model the evolver itself as a standard Meta-Skill (`skill-evolver/SKILL.md`), evaluated by `roi_gain_per_dollar` using the exact same 4 immutable primitives.

---

## ⚡ Live Evolution in 2 Seconds

Run `skill-dgm evolve` on the bundled `csv-cleaner-skill` example — starting from a noisy 15-line prompt with 0 scripts (`task=0.429`), it autonomously synthesizes a verified script (`SCRIPTIFY` → `1.000`) and empirically prunes hitchhiking bloat (`ABLATE` → 13 lines, `1.000` on unseen `holdout`):

```text
=== Skill-DGM Lineage Archive ===
└── gen0 c185f6a2 fit=0.510 task=0.429 lift=+0.500 lines=15 scripts=0 [SPEC]
    └── gen1 eeb7f603 fit=0.996 task=1.000 lift=+1.000 lines=18 scripts=2 [SPEC]
        ├── gen2 fbe0b969 fit=0.996 task=1.000 lift=+1.000 lines=13 scripts=2 [BEST SPEC]
        └── gen4 682f8f57 fit=0.996 task=1.000 lift=+1.000 lines=14 scripts=2 [SPEC]

Exported clean standard Skill 'csv-cleaner' (fbe0b969, fitness=0.9964) -> ./dist/csv-cleaner-skill
```

---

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

Everything in Skill-DGM converges into **4 immutable, homoiconic primitives** and a **6-stage cost funnel** that blocks ~90% of bad mutations before spending LLM tokens:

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
L1  Skill Script Self-Tests            (0 USD: runs scripts/tests/ in isolated temp sandbox)
 ↓
L2  Trigger Routing Screen             (Low cost: target Skill vs companion_skills collision check)
 ↓
L3  Smoke + Parent Failed Tasks        (trials=1: immediate must_pass regression gate)
 ↓
L4  Full Train Statistical Eval        (trials=N: robust_score = mean - 0.5*std, Lift vs No-Skill Baseline)
 ↓
L5  Champion ABLATE + Holdout Audit    (Leave-one-out bloat pruning + unseen holdout generalization check)
```

For full JSON/YAML schemas (`bench.yaml`, `Trajectory`, `EvalReceipt`, `MutationEvent`), read **[SPEC.md](./SPEC.md)**.

</details>

---

## 🚀 30-Second Quick Start

Skill scripts and script self-tests require a local Linux Docker daemon with access to the task directories.

```bash
git clone https://github.com/JoeJiang-927117/Skill-DGM.git
cd Skill-DGM
pip install -e .
docker pull python:3.12-slim

# 1. Run L0 static lint & L1 script self-tests on any standard Skill
skill-dgm lint ./examples/csv-cleaner-skill

# 2. Evolve a Skill locally (zero API key required in mock mode)
skill-dgm evolve ./examples/csv-cleaner-skill \
  --bench ./examples/csv-cleaner-bench/bench.yaml \
  --runner mock \
  --generations 4

# 3. Inspect the Darwinian Archive lineage tree & render SVG evolution curve
skill-dgm tree --state-dir .skill-dgm
skill-dgm report --state-dir .skill-dgm -o ./evolution-report.svg

# 4. Export the best Skill snapshot cleanly (zero .skill-dgm pollution)
skill-dgm export --state-dir .skill-dgm --best -o ./dist/csv-cleaner-skill
```

### Run With Real LLMs (OpenAI / DeepSeek / Qwen / Ollama / Claude Code)

Works with **any OpenAI-compatible API** out of the box (zero extra SDK needed; see [`.env.example`](./.env.example)):

```bash
export SKILL_DGM_BASE_URL="https://api.deepseek.com/v1"
export SKILL_DGM_API_KEY="sk-..."
export SKILL_DGM_MODEL="deepseek-chat"

# Real multi-turn tool-using agent + real LLMMutator
skill-dgm evolve ./examples/csv-cleaner-skill \
  --bench ./examples/csv-cleaner-bench/bench.yaml \
  --runner openai \
  --mutator llm \
  --generations 10 \
  --budget 2.0

# Claude Code requires a local SKILL_DGM_CLAUDE_IMAGE with the CLI,
# ANTHROPIC_API_KEY and a bench configured with network: allow.
skill-dgm evolve ./examples/csv-cleaner-skill \
  --bench ./path/to/network-enabled-bench.yaml \
  --runner claude-code \
  --mutator llm
```

### Bundled Examples

| Example | What It Demonstrates |
| :--- | :--- |
| [`examples/csv-cleaner-skill`](./examples/csv-cleaner-skill) + [`bench.yaml`](./examples/csv-cleaner-bench/bench.yaml) | End-to-end `file_assert` graders, `SCRIPTIFY` script + L1 test synthesis, `must_pass` gate, and empirical `ABLATE` pruning |
| [`examples/json-migrator-skill`](./examples/json-migrator-skill) + [`bench.yaml`](./examples/json-migrator-bench/bench.yaml) | `workspace.fixture_dir` sandboxes and continuous-score structured JSON `command` graders (`0.0 ~ 1.0`) |

---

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
