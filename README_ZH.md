<div align="center">

<img src="./assets/banner.svg" alt="Skill-DGM — 面向 Agent Skills 的达尔文哥德尔机" width="96%" />

<br />

<p>
  <strong>告别手工微调易碎的 <code>SKILL.md</code> 提示词。把真实失败轨迹自动编译成会自我进化、脚本固化、实证瘦身的标准化 Agent Skill —— 零污染导出，即插即用于 Claude Code、Codex、Cursor、Antigravity 等任意支持 Skill 规范的 Agent。</strong>
</p>

<p>
  <a href="./README.md">English</a> | <strong>简体中文</strong>
</p>

<p>
  <a href="#-30-秒快速体验">
    <img alt="30 秒快速体验" src="https://img.shields.io/badge/⚡_30秒快速体验-本地零Key跑通进化树-059669?style=for-the-badge" />
  </a>
  &nbsp;
  <a href="./SPEC.md">
    <img alt="v3 协议规范" src="https://img.shields.io/badge/📖_v3_协议规范-4大不可变同构原语-2563EB?style=for-the-badge" />
  </a>
  &nbsp;
  <a href="https://github.com/JoeJiang-927117/Super-Knowledge-Base">
    <img alt="姐妹项目 ZHIXU" src="https://img.shields.io/badge/🧠_生态姐妹项目-ZHIXU_知序知识库-7C3AED?style=for-the-badge" />
  </a>
</p>

<p>
  <a href="#为什么需要-skill-dgm">核心痛点</a> ·
  <a href="#-2-秒实测进化效果">实测效果</a> ·
  <a href="#-横向对比">横向对比</a> ·
  <a href="#-v3-核心架构">架构设计</a> ·
  <a href="#-30-秒快速体验">快速上手</a> ·
  <a href="#-local-first-agent-开源生态矩阵">关联生态（知序 ZHIXU）</a> ·
  <a href="#-开源协议">Apache-2.0 协议</a>
</p>

<p>
  <a href="https://github.com/JoeJiang-927117/Skill-DGM/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/JoeJiang-927117/Skill-DGM/actions/workflows/ci.yml/badge.svg" /></a>
  <a href="./LICENSE"><img alt="License: Apache-2.0" src="https://img.shields.io/badge/License-Apache--2.0-2563EB?style=flat-square" /></a>
  <a href="https://github.com/JoeJiang-927117/Skill-DGM/releases/latest"><img alt="Release" src="https://img.shields.io/badge/Release-v0.1.0-059669?style=flat-square" /></a>
  <img alt="Python 3.11+" src="https://img.shields.io/badge/Python-3.11%2B-3776AB?style=flat-square&logo=python&logoColor=white" />
  <img alt="Standard SKILL.md" src="https://img.shields.io/badge/规范兼容-标准_SKILL.md-0EA5E9?style=flat-square" />
  <img alt="Compatible Runtimes" src="https://img.shields.io/badge/生态兼容-Claude_Code_%7C_Codex_%7C_Cursor_%7C_Antigravity-4F46E5?style=flat-square" />
  <img alt="Zero Pollution" src="https://img.shields.io/badge/产物导出-零污染标准目录-10B981?style=flat-square" />
  <a href="https://github.com/JoeJiang-927117/Skill-DGM/stargazers"><img alt="GitHub Stars" src="https://img.shields.io/github/stars/JoeJiang-927117/Skill-DGM?style=flat-square&color=F59E0B" /></a>
</p>

</div>

---

## 为什么需要 Skill-DGM？

Sakana AI 提出的 **Darwin Gödel Machine（达尔文哥德尔机，DGM）** 证明了智能体可以通过“开放式进化归档树 + 经验评测验证”实现递归自我进化。但原版 DGM 直接改写整个 Coding Agent 底层源码，**成本高、易改崩，且进化成果被死锁在单一框架里**。

与此同时，Claude Code、Codex、Cursor、Antigravity 等主流 Agent 已广泛采用标准化的 **Agent Skills（`SKILL.md` + `scripts/` + `references/`）** —— 但今天的 Skill 仍是静态文档：**写完即腐化、越补规则越臃肿、踩过的坑永远不会自动长记性**。

**Skill-DGM 把 DGM 的自进化范式下沉到标准 Skill 层**：

- **超越纯 Prompt 调优（`SCRIPTIFY` 脚本固化）**：遇到 LLM 反复出错的确定性步骤（编码、日期、格式校验），不是无限追加规则，而是自动抽离成 `scripts/` 确定性代码并附带零 Token 消耗的 L1 单元测试。
- **科学防膨胀（`ABLATE` 实证消融）**：每产出阶段性冠军 Skill，自动按段落做**留一法消融评测**——删掉后分数不降的“搭便车废话”直接永久切除。
- **抗噪声与防作弊**：引入 **No-Skill Baseline 净增益（Lift）**、`must_pass` 回归门禁、多 Trial 方差惩罚，以及对进化引擎完全不可见的 `holdout` 泛化集。
- **资产零污染导出**：所有归档树、缓存、轨迹和反面记忆全部隔离在外部 `.skill-dgm/`，任意节点导出即 100% 合规的标准 Skill 目录。
- **同构自指元进化（真正的 DGM）**：Phase 3 计划将进化器建模为标准 Meta-Skill（`skill-evolver/SKILL.md`），用 `roi_gain_per_dollar`（每美元净提分）在同一套四原语内核上递归进化。

---

## ⚡ 2 秒实测进化效果

在仓库自带的 `csv-cleaner-skill` 示例上运行 `skill-dgm evolve`：从存在冗余段落、0 脚本的初始 Skill（`task=0.429`）出发，自动完成 **`SCRIPTIFY`（生成脚本与 L1 单测 → `1.000`）** 与 **`ABLATE`（精准切除冗余段落瘦身至 13 行 → 未知 `holdout` 集 `1.000`）**：

```text
=== Skill-DGM Lineage Archive ===
└── gen0 c185f6a2 fit=0.510 task=0.429 lift=+0.500 lines=15 scripts=0 [SPEC]
    └── gen1 eeb7f603 fit=0.996 task=1.000 lift=+1.000 lines=18 scripts=2 [SPEC]
        ├── gen2 fbe0b969 fit=0.996 task=1.000 lift=+1.000 lines=13 scripts=2 [BEST SPEC]
        └── gen4 682f8f57 fit=0.996 task=1.000 lift=+1.000 lines=14 scripts=2 [SPEC]

Exported clean standard Skill 'csv-cleaner' (fbe0b969, fitness=0.9964) -> ./dist/csv-cleaner-skill
```

---

## 🔍 横向对比

| 对比维度 | 手写静态 `SKILL.md` | Prompt 自动调优（DSPy / TextGrad） | 原版 DGM（Sakana AI） | **Skill-DGM（本项目）** |
| :--- | :---: | :---: | :---: | :---: |
| **进化粒度** | 人工维护静态文本 | 单条 Prompt / 模板 | 整个 Agent 底层代码 | **标准 `SKILL.md` + `scripts/` + `references/`** |
| **错误沉淀为脚本（`SCRIPTIFY`）** | 人工手写 | 不支持 | 支持（绑定单一框架） | **支持（可移植 `scripts/` + L1 单测）** |
| **实证防膨胀（`ABLATE`）** | 无 | 无 | 无 | **支持（留一法自动切除冗余段落）** |
| **反面记忆（不反复踩坑）** | 无 | 有限 | 仅保留归档 | **支持（`MutationEvent` 因果账本）** |
| **评测成本控制** | — | 每步全量评测 | 高昂基准重跑 | **6 级低成本漏斗 + 内容寻址缓存** |
| **跨 Agent 可移植性** | 高 | 绑定框架 | 单一底座 | **100% 零污染标准 Skill 导出** |
| **自指元进化（Gödel 层）** | 无 | 无 | 支持 | Phase 3 规划中 |

---

## 🧬 v3 核心架构

整个系统收束为 **4 个不可变同构原语** 与 **6 级成本漏斗**（把 90% 无效变异挡在消耗 LLM Token 之前）：

```text
┌───────────────────┐     沙盒评测     ┌───────────────────┐
│  1. SkillSnapshot │ ──────────────▶ │   2. TaskSpec     │
│  (sha256 不可变目录)│                 │  (human/trace/gen)│
│  • 业务 Skill      │                 │  • 伴生生态上下文   │
│  • Meta-Skill 同构 │                 │  • Train/Holdout  │
└─────────┬─────────┘                 └─────────┬─────────┘
          │                                     │
          │ 原子变异                             │ 6 级漏斗 + 内容缓存
          ▼                                     ▼
┌───────────────────┐   FailureDigest  ┌───────────────────┐
│  4. MutationEvent │ ◀────────────── │   3. EvalReceipt  │
│  • 单一原子假设    │                 │  • eval_key 缓存   │
│  • 逐题因果+教训   │                 │  • L1/L2/L3 轨迹   │
│  • 每美元 ROI      │                 │  • 相对基线净增益   │
└───────────────────┘                 └───────────────────┘
```

完整 JSON/YAML 协议规范见 **[SPEC.md](./SPEC.md)**。

---

## 🚀 30 秒快速体验

运行 Skill 脚本和脚本自测需要本地 Linux Docker 守护进程，并能挂载任务目录。

```bash
git clone https://github.com/JoeJiang-927117/Skill-DGM.git
cd Skill-DGM
pip install -e .
docker pull python:3.12-slim

# 1. 对任意标准 Skill 跑 L0 静态生态检查 + L1 脚本单测
skill-dgm lint ./examples/csv-cleaner-skill

# 2. 本地零 API Key 跑通完整自进化闭环（Mock 演示模式）
skill-dgm evolve ./examples/csv-cleaner-skill \
  --bench ./examples/csv-cleaner-bench/bench.yaml \
  --runner mock \
  --generations 4

# 3. 查看达尔文进化树并导出 SVG 可视化进化曲线
skill-dgm tree --state-dir .skill-dgm
skill-dgm report --state-dir .skill-dgm -o ./evolution-report.svg

# 4. 零污染导出最优标准 Skill
skill-dgm export --state-dir .skill-dgm --best -o ./dist/csv-cleaner-skill
```

### 接入真实大模型（DeepSeek / OpenAI / 通义千问 / Ollama / Claude Code）

内置零额外依赖的 **OpenAI 兼容接口适配器**（详见 [`.env.example`](./.env.example)）：

```bash
export SKILL_DGM_BASE_URL="https://api.deepseek.com/v1"
export SKILL_DGM_API_KEY="sk-..."
export SKILL_DGM_MODEL="deepseek-chat"

# 真实多轮工具调用 Agent + 真实 LLMMutator
skill-dgm evolve ./examples/csv-cleaner-skill \
  --bench ./examples/csv-cleaner-bench/bench.yaml \
  --runner openai \
  --mutator llm \
  --generations 10 \
  --budget 2.0

# Claude Code 需在本地 SKILL_DGM_CLAUDE_IMAGE 镜像中安装 CLI，
# 设置 ANTHROPIC_API_KEY，并在所用 bench 中显式配置 network: allow。
skill-dgm evolve ./examples/csv-cleaner-skill \
  --bench ./path/to/network-enabled-bench.yaml \
  --runner claude-code \
  --mutator llm
```

---

## 🧠 Local-First Agent 开源生态矩阵

打造可审计、能进化的个人/团队 AI Agent，离不开 **长期知识记忆** 与 **自进化技能库** 两块拼图：

| 开源项目 | 在 Agent 栈中的定位 | 核心特点 |
| :--- | :--- | :--- |
| **[知序 · ZHIXU (Super-Knowledge-Base)](https://github.com/JoeJiang-927117/Super-Knowledge-Base)** | **长期知识记忆与可信检索底座** | 丢进杂乱 PDF / Word / Excel / PPT / Markdown → 自动沉淀为可审计的本地 Markdown Wiki + Git 版本链 + 知识图谱 + MCP Server（零 Docker/ES，支持 Ollama，Apache-2.0）。 |
| **Skill-DGM** *(本仓库)* | **自进化技能编译器** | 把任务结果与失败轨迹转化为经过沙盒验证、脚本固化、无膨胀冗余的标准 `SKILL.md` 资产包。 |

> **知识底座（[知序 ZHIXU](https://github.com/JoeJiang-927117/Super-Knowledge-Base)）+ 行动技能自进化（Skill-DGM）** = 一套完全本地化、可审计、Git 版本化的 AI Agent 基础设施。

---

## 🗺️ 路线图

- [x] **Phase 1 — v3 核心内核**：4 大不可变原语、内容寻址缓存、L0/L1 零成本门禁、达尔文归档与专家保护、No-Skill Baseline 净增益、`SCRIPTIFY` 与实证 `ABLATE`、SVG 曲线报告、GitHub Actions CI、CLI 与 2 套完整示例。
- [x] **Phase 2a — 真实大模型与外部 CLI 适配**：零额外依赖 `OpenAICompatibleRunner`（DeepSeek / OpenAI / Qwen / Ollama）、带反面记忆的 `LLMMutator`、`ClaudeCodeRunner` stream-json 适配器。
- [ ] **Phase 2b — 冷启动与动态基准**：动态种子 `generators`、真实失败日志一键转评测集（`imported_trace`），以及面向黑盒 CLI 的沙盒侧信道 `skill_usage` 审计。
- [ ] **Phase 3 — 同构 Meta-DGM 与对抗共进化**：开启 `skill-evolver` Meta-Skill 自指进化（直接以 `roi_gain_per_dollar` 为目标函数）+ 基准饱和自动出题共进化。

---

## 📄 开源协议

- **开源许可证**：采用 **[Apache License, Version 2.0](./LICENSE)** 开源（商业友好，包含明确专利授权；二次分发或衍生作品请保留 [LICENSE](./LICENSE) 与 [NOTICE](./NOTICE)）。
- **安全说明**：沙盒隔离边界与漏洞上报流程见 [SECURITY.md](./SECURITY.md)。
- **参与贡献**：欢迎提交新 Runner 适配器、新示例 Skill 或评测基准，详见 [CONTRIBUTING.md](./CONTRIBUTING.md)。

---

## ⭐ 支持项目 & Star History

如果 **Skill-DGM** 给了你关于“Agent Skill 自进化”的新启发，欢迎点个 **Star ⭐** 支持一下！也欢迎顺手看看姐妹项目 **[知序 · ZHIXU](https://github.com/JoeJiang-927117/Super-Knowledge-Base)**！

<div align="center">
  <a href="https://star-history.com/#JoeJiang-927117/Skill-DGM&Date">
    <img src="https://api.star-history.com/svg?repos=JoeJiang-927117/Skill-DGM&type=Date" alt="Skill-DGM Star History Chart" width="640" />
  </a>
</div>
