# Security Policy

## Scope & Sandbox Model

Because **Skill-DGM** can synthesize and execute deterministic helper scripts (via `SCRIPTIFY` and `scripts/tests/`), untrusted or mutated Skill code must always be evaluated inside isolated sandboxes:

- **Default Network Isolation**: `bench.yaml` enforces `runtime.sandbox.network: none` by default.
- **Read-Only Skill Mounts**: `runtime.sandbox.readonly_skill_dir: true` prevents evaluated agents from tampering with the source Skill directory during task execution.
- **Post-Execution Grading**: Grader scripts and hidden assertions are never mounted into the agent-accessible workspace during execution.
- **Holdout Isolation**: Tasks marked `split: holdout` are strictly invisible to the Evolver and Diagnoser.

> When connecting real LLM runners (`ClaudeCodeRunner`, `CodexRunner`, or custom API agents) in production or CI, run evaluations inside container/VM isolation (e.g., Docker with `--network=none`, memory/CPU quotas, and ephemeral volumes).

## Reporting a Vulnerability

If you discover a security vulnerability (such as sandbox escape, grader tampering, or unsafe shell/YAML handling), please **do not** open a public issue. Instead, report it privately via GitHub Security Advisories on this repository or contact the maintainer directly.
