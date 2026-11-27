# Security Policy

## Scope & Sandbox Model

The built-in runners use a local Linux Docker daemon for shell commands, Skill scripts and L1 self-tests. Pull `python:3.12-slim` before first use. To provide additional tools, set `SKILL_DGM_SANDBOX_IMAGE` to a trusted local image. The daemon must see the same temporary directories as the CLI user.

- Each command gets a fresh container, a read-only root filesystem and Skill mount, and a writable task workspace. Commands run with dropped capabilities, a timeout, one CPU, 256 MiB of memory and a 64-process limit. Only the task workspace persists between tool calls. The host filesystem backing that directory determines the aggregate storage quota.
- The default task network is `none`. An explicit `network: allow` enables networking for runner commands. L1 self-tests, setup commands and command graders run offline. Only the grader container receives the benchmark directory, read-only. Treat benchmark definitions and custom Python runner plugins as trusted controller inputs.
- The OpenAI-compatible runner makes model requests from the controller. Its shell containers receive no model credentials. Claude Code runs the CLI itself inside an operator-supplied `SKILL_DGM_CLAUDE_IMAGE` with `network: allow` and forwards `ANTHROPIC_API_KEY` to that container. Use a dedicated scoped credential and trusted Skills for that mode.
- A Docker startup failure aborts execution. Host-side evaluation accepts regular output files and directories. Use independent state directories for evolution runs on different models or benchmarks because archived lineage fitness belongs to one experiment.

## Reporting a Vulnerability

If you discover a security vulnerability (such as sandbox escape, grader tampering, or unsafe shell/YAML handling), please **do not** open a public issue. Instead, report it privately via GitHub Security Advisories on this repository or contact the maintainer directly.
