"""L0 Static & Ecosystem Skill Linter + L1 Script Self-Test Gate (zero LLM cost)."""

from __future__ import annotations

import ast
import re
import tempfile
from dataclasses import dataclass, field
from pathlib import Path

from skill_dgm.sandbox import run_isolated
from skill_dgm.models import EcosystemConfig
from skill_dgm.skill.package import copy_skill_clean, estimate_tokens, iter_skill_files, parse_skill_md

ABSOLUTE_PATH_RE = re.compile(r"(?:[A-Za-z]:\\Users\\|/Users/|/home/[a-zA-Z0-9_-]+/)")
PRIVATE_TOOL_PATTERNS = [
    re.compile(r"\bNotebookEdit\b"),
    re.compile(r"\bTodoWrite\b"),
]


@dataclass
class LintReport:
    passed: bool
    errors: list[str] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)


def lint_skill(skill_dir: Path, ecosystem: EcosystemConfig | None = None) -> LintReport:
    """L0 Gate: Validate standard SKILL.md format, portability, syntax, and ecosystem budget."""
    eco = ecosystem or EcosystemConfig()
    errors: list[str] = []
    warnings: list[str] = []

    skill_md = skill_dir / "SKILL.md"
    if not skill_md.is_file():
        return LintReport(passed=False, errors=["Missing required SKILL.md file."])

    text = skill_md.read_text(encoding="utf-8")
    frontmatter, body = parse_skill_md(text)

    if not frontmatter:
        errors.append("SKILL.md must begin with valid YAML frontmatter (--- ... ---).")
    else:
        name = str(frontmatter.get("name", "")).strip()
        description = str(frontmatter.get("description", "")).strip()
        if not name:
            errors.append("YAML frontmatter missing non-empty 'name'.")
        elif not re.fullmatch(r"[a-z0-9][a-z0-9_-]{0,63}", name):
            warnings.append(
                f"Skill name '{name}' should be lowercase kebab/snake_case (<=64 chars)."
            )

        if not description:
            errors.append("YAML frontmatter missing non-empty 'description'.")
        else:
            desc_tokens = estimate_tokens(description)
            if desc_tokens > eco.max_description_tokens:
                errors.append(
                    f"Description too long ({desc_tokens} est. tokens > max {eco.max_description_tokens})."
                )

    if not body.strip():
        errors.append("SKILL.md body is empty.")

    line_count = len(text.splitlines())
    if line_count > eco.max_skill_lines:
        warnings.append(
            f"SKILL.md has {line_count} lines (recommended <= {eco.max_skill_lines}; move detail to references/)."
        )

    if ABSOLUTE_PATH_RE.search(text):
        errors.append("SKILL.md contains hardcoded user-specific absolute paths (breaks portability).")

    for pat in PRIVATE_TOOL_PATTERNS:
        if pat.search(text):
            warnings.append(f"SKILL.md references runtime-specific tool '{pat.pattern}'.")

    # Validate Python scripts parse cleanly (syntax gate)
    for rel in iter_skill_files(skill_dir):
        if rel.suffix == ".py":
            py_path = skill_dir / rel
            try:
                ast.parse(py_path.read_text(encoding="utf-8"), filename=rel.as_posix())
            except SyntaxError as exc:
                errors.append(f"Python syntax error in {rel.as_posix()}: {exc}")

    return LintReport(passed=len(errors) == 0, errors=errors, warnings=warnings)


def run_script_self_tests(skill_dir: Path, timeout_sec: int = 30) -> tuple[bool, str]:
    """L1 Gate: Run skill's own scripts/tests unit tests in an isolated temp copy (0 tokens)."""
    tests_dir = skill_dir / "scripts" / "tests"
    if not tests_dir.is_dir():
        return True, "No scripts/tests directory; skipped L1 self-tests."

    with tempfile.TemporaryDirectory(prefix="skill_dgm_l1_") as tmp:
        tmp_skill = Path(tmp) / "skill"
        copy_skill_clean(skill_dir, tmp_skill)
        workspace = Path(tmp) / "work"
        workspace.mkdir()
        proc = run_isolated(
            ["python", "-m", "unittest", "discover", "-s", "scripts/tests", "-v"],
            workspace=workspace, skill=tmp_skill, cwd="/skill", timeout=timeout_sec,
        )
        output = (proc.stdout + "\n" + proc.stderr).strip()
        return proc.returncode == 0, output
