# Skill-DGM v3 架构与核心协议规范（SPEC）

本文档定义 **Skill-DGM** 的 v3 核心数据协议、评测漏斗与进化机制，确保系统 **Agent-agnostic（兼容标准 `SKILL.md` 规范）**、**资产零污染**，并为后续 **Meta-Skill 同构自指进化** 预留完整闭环。

---

## 1. 核心设计原则

1. **标准资产零污染**：所有进化元数据、归档快照、评测缓存、执行轨迹统一保存在外部状态目录（默认 `.skill-dgm/`），不向目标 Skill 目录写入任何私有字段。
2. **四原语同构内核**：业务 Skill 进化与 Meta-Skill（进化器自身）自指进化共享完全相同的 4 个不可变数据对象：`SkillSnapshot`、`TaskSpec`、`EvalReceipt`、`MutationEvent`。
3. **实证与抗噪优先**：以 **No-Skill Baseline 净增益（Lift）**、**逐题得分向量（防标量坍缩）**、**`must_pass` 回归门禁** 和 **实证消融（`ABLATE`）** 替代盲目贪心调优。

---

## 2. 四个不可变核心原语

### 2.1 `SkillSnapshot`（内容寻址的技能快照）
代表某一时刻一个完整、合规的标准 Skill 目录：
- `sha256`: 目录内所有相对路径与文件字节计算出的确定性内容哈希（作为全局主键）。
- `name` / `description`: 从 `SKILL.md` YAML frontmatter 解析。
- `role`: `"target"`（业务技能）或 `"meta_evolver"`（进化器自身技能，实现 DGM 同构自指）。
- `parent_shas`: 父代哈希列表（单亲变异 1 个，`CROSSOVER` 2 个，初始根节点为空）。
- `stats`: `skill_md_lines`, `description_tokens_est`, `script_count`, `reference_count`。

### 2.2 `TaskSpec` 与 `bench.yaml`（评测基准协议）
统一描述静态任务、动态种子生成任务、真实日志导入任务与对抗合成任务：

```yaml
version: "3"
name: "csv-cleaner-bench"

runtime:
  sandbox:
    network: "none"
    readonly_skill_dir: true
    timeout_sec: 120
    max_turns: 15

ecosystem:
  max_skill_lines: 400
  max_description_tokens: 80
  companion_skills:
    - name: "excel-formatter"
      difficulty: "hard"
      description: "Format Excel workbooks (.xlsx) with styles and formulas."

evaluation:
  run_no_skill_baseline: true
  trials:
    smoke: 1
    train: 3
    holdout: 3
  variance_penalty: 0.5
  smoke_tags: ["smoke"]
  promote_threshold: 0.5

funnel:
  run_script_self_tests: true
  cache_dir: ".skill-dgm/cache"
  ablate_every_n_champions: 3

fitness:
  weights:
    task_score: 0.85
    trigger_score: 0.15
  penalties:
    line_overflow_penalty: 0.001
    token_penalty_per_10k: 0.01

tasks:
  - id: "core-utf8-preserve"
    split: "train"              # train | holdout（holdout 对 Evolver 严格不可见）
    provenance: "human"         # human | imported_trace | synthesized | meta_eval
    must_pass: true
    weight: 2.0
    tags: ["smoke", "encoding"]
    prompt: "清洗 raw.csv 输出 clean.csv..."
    workspace:
      files:
        "raw.csv": "name,date\nAlice,2024/3/5\n"
    graders:
      - type: "file_assert"
        weight: 0.5
        checks:
          - path: "clean.csv"
            exists: true
            regex_match: "2024-03-05"
      - type: "command"
        weight: 0.5
        run: "python check.py clean.csv"
```

### 2.3 `EvalReceipt` & `Trajectory`（内容寻址评测回执与分级轨迹）
单任务单次评测的缓存键：
```text
eval_key = sha256(skill_sha256 | task_sha256 | seed | runner_id | model_id)
```

为了兼容所有外部 Agent CLI，Runner 显式声明可观测性分级 `observability_level`：
- **`L3_FULL`**：完整 `steps` + `thinking` + `token` + 精确 `skill_usage`（如 BuiltinRunner、Claude Code `stream-json`）。
- **`L2_TOOLS`**：仅有工具调用与输出，无 thinking/token 明细。
- **`L1_BLACKBOX`**：仅最终文本、退出状态与 `workspace_diff`，配合沙盒侧信道审计 `sidechannel_skill_usage`。

`EvalReceipt` 聚合多次 Trial 统计：
- `mean_score`, `std_score`, `robust_score = max(0, mean - variance_penalty * std)`
- `baseline_score`, `lift_vs_baseline = robust_score - baseline_score`
- `is_flaky`: 同题多 Trial 同时存在通过与失败时为 `true`，供 `Diagnoser` 进行成对轨迹对照归因。

### 2.4 `MutationEvent`（因果变异账本与反面记忆）
记录每一次变异尝试（包括被拒绝的失败尝试）：
- `mutation_id`, `evolver_skill_sha`（标记由哪一版 Meta-Skill 生成）
- `parent_shas`, `child_sha`
- `operator`: `PATCH_DOC` | `PATCH_SCRIPT` | `SCRIPTIFY` | `ROUTE` | `CROSSOVER` | `ABLATE`
- `blast_radius`: `description` | `single_section` | `single_script` | `multi_file`
- `diagnosis`: `target_tasks`, `root_cause`, `hypothesis`
- `outcome`: `verdict` (`accepted` | `rejected_linter` | `rejected_script_test` | `rejected_regression` | `rejected_no_gain`), `fitness_delta`, `improved_tasks`, `regressed_tasks`, `lesson_learned`
- `cost_usd`, `roi_gain_per_dollar = fitness_delta / max(cost_usd, 1e-4)`

---

## 3. 六级评测漏斗（Evaluation Funnel）

```text
L0 静态格式与生态 Linter        (0 USD: frontmatter、描述 Token 上限、行数、相对路径/安全规则)
 ↓
L1 Skill 自带脚本自检测试       (0 USD: 若存在 scripts/tests/，优先在沙盒跑单测)
 ↓
L2 Trigger 路由快速筛查         (低成本: 目标 Skill + companion_skills 路由判别)
 ↓
L3 Smoke + 父代错题重放         (trials=1: 快速过滤未解决目标缺陷的变体)
 ↓
L4 Full Train 统计评测          (trials=N: 校验 must_pass 门禁、计算逐题向量与 Lift)
 ↓
L5 冠军实证消融 + Hold-out      (仅刷新前沿或导出前触发，留一法切除搭便车废话)
```

---

## 4. 达尔文归档采样策略（Archive Selector）

Archive 保存每个节点的 `per_task_scores` 向量与 `children_count`，父代选择结合三类候选：
1. **DGM 性能 × 新奇度加权采样**：$P(i) \propto \sigma(\alpha \cdot (\text{fitness}_i - \bar{f})) \cdot \frac{1}{1 + \text{children}_i}$
2. **专家/稀有题节点保护**：凡是在任意单个任务上保持全场最高分的节点，强制保留在活跃池中，供 `CROSSOVER` 杂交。
3. **反面记忆注入**：每次选中父代后，自动提取其名下最近 `rejected_*` 的 `MutationEvent.outcome.lesson_learned`，防止 Evolver 重复踩坑。
