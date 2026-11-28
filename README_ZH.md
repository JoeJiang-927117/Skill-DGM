<div align="center">

<img src="./assets/banner.svg" alt="Skill-DGM — Darwin Gödel Machine for Agent Skills" width="96%" />

<p>输入一个标准 Skill 和一组任务，评测每次修改，导出通过必过任务的最佳版本。</p>

<p><a href="./README.md">English</a> · <strong>简体中文</strong></p>

<a href="https://github.com/JoeJiang-927117/Skill-DGM/actions/workflows/ci.yml"><img alt="CI" src="https://github.com/JoeJiang-927117/Skill-DGM/actions/workflows/ci.yml/badge.svg" /></a>
<img alt="Python 3.11+" src="https://img.shields.io/badge/Python-3.11%2B-3776AB" />
<a href="./LICENSE"><img alt="Apache 2.0" src="https://img.shields.io/badge/License-Apache_2.0-238636" /></a>

[快速开始](#quick-start) · [实测数据](#benchmark) · [模型接入](#providers) · [协议规范](./SPEC.md)

</div>

Skill-DGM 从 `SKILL.md`、辅助脚本和评测基准出发，记录每一版 Skill 的得分和修改原因。在 CSV 示例中，进化器先把日期处理写成带单测的脚本，再尝试逐段删除说明文字。归档保留所有已接受的快照，可以查看谱系，也可以导出任意指定版本。

<a id="quick-start"></a>

## 快速开始

需要 Python 3.11+ 和能挂载本地工作目录的 Linux Docker 守护进程。以下示例使用 Mock runner，全程在本地执行。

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

## CSV 示例实测

2026-11-28，在全新状态目录中使用 **Mock runner、启发式变异器和 Docker** 跑了 4 代。基准含 2 道训练题和 1 道留出题。下表列出冠军所在分支的三个快照。

| 快照 | 变更 | 训练任务得分 | `SKILL.md` 行数 |
| --- | --- | ---: | ---: |
| `c185f6a2` | 初始 Skill | 0.429 | 15 |
| `eeb7f603` | 增加清洗脚本和单测 | 1.000 | 18 |
| `fbe0b969` | 删除冗余段落，导出冠军 | 1.000 | 13 |

冠军在留出题上得 **1.000**，同题无 Skill 对照为 **0.000**。重复评测得到相同结果，新增模拟费用从 0.012600 美元降至 0。这里验证的是本地评测流程；真实服务的模型表现和价格需要单独测量。

[机器可读运行记录](./docs/benchmarks/csv-cleaner-mock.json) · [基准定义](./examples/csv-cleaner-bench/bench.yaml)

## 内置示例

| Skill | 评测内容 |
| --- | --- |
| [CSV 清洗](./examples/csv-cleaner-skill) | 文件断言、脚本与单测生成、段落消融 |
| [JSON 配置迁移](./examples/json-migrator-skill) | 读取目录夹具，使用命令评分器检查迁移结果 |

<details>
<summary>实验恢复、费用和覆盖导出</summary>

运行与复现实验时请留意以下行为。

- `--budget` 按本次调用返回的用量估算费用。零预算不会启动模型调用。单次请求（外部 CLI 为一次调用）可能越过剩余额度，随后停止。缓存保留原始费用，本次命中费用为零。Mock 的费用为模拟值。
- `eval --split holdout` 在启用基线时对同一批留出题运行无 Skill 对照。关闭基线后，Lift 显示为 `N/A`。执行失败的轨迹保存在状态目录的 `failures/`，下次会重新评测。
- `evolve` 恢复时核对模型、基准和评分输入。更换实验或从缺少实验标识的旧归档开始时，请使用新的 `--state-dir`。旧归档仍可查看和导出。
- `export --best` 要求快照通过全部必过任务。按 SHA 可导出诊断样本。替换已有的非空导出目录时，显式传入 `--overwrite`。

</details>

<a id="providers"></a>

## 模型接入

内置零额外依赖的 **OpenAI 兼容接口适配器**（详见 [`.env.example`](./.env.example)）：

```bash
export SKILL_DGM_BASE_URL="https://api.deepseek.com/v1"
# 在环境的密钥设置中绑定 SKILL_DGM_API_KEY
# 将 SKILL_DGM_MODEL 设为账户当前可用的模型 ID

# 真实多轮工具调用 Agent + 真实 LLMMutator
skill-dgm evolve ./examples/csv-cleaner-skill \
  --bench ./examples/csv-cleaner-bench/bench.yaml \
  --runner openai \
  --mutator llm \
  --generations 10 \
  --budget 2.0 \
  --state-dir .skill-dgm/provider-run

# Claude Code 需在本地 SKILL_DGM_CLAUDE_IMAGE 镜像中安装 CLI，
# 设置 ANTHROPIC_API_KEY，并在所用 bench 中显式配置 network: allow。
skill-dgm evolve ./examples/csv-cleaner-skill \
  --bench ./path/to/network-enabled-bench.yaml \
  --runner claude-code \
  --mutator llm
```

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

整个系统收束为 **4 个不可变同构原语** 与 **6 级成本漏斗**：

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
