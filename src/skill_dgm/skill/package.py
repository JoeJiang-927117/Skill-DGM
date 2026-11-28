"""Skill package loading, content-addressed hashing, diffing, and clean export."""

from __future__ import annotations

import hashlib
import re
import shutil
import tempfile
from pathlib import Path
from typing import Any

import yaml

from skill_dgm.models import SkillRole, SkillSnapshot, SkillStats

FRONTMATTER_RE = re.compile(r"\A---\s*\r?\n(.*?)\r?\n---\s*(?:\r?\n(.*))?\Z", re.DOTALL)


def estimate_tokens(text: str) -> int:
    """Lightweight deterministic token estimator (~4 chars/token for mixed prose)."""
    if not text:
        return 0
    return max(1, (len(text) + 3) // 4)


def parse_skill_md(content: str) -> tuple[dict[str, Any], str]:
    """Parse YAML frontmatter and markdown body from SKILL.md."""
    match = FRONTMATTER_RE.match(content)
    if not match:
        return {}, content
    raw_fm, body = match.group(1), match.group(2) or ""
    frontmatter = yaml.safe_load(raw_fm) or {}
    if not isinstance(frontmatter, dict):
        frontmatter = {}
    return frontmatter, body


def render_skill_md(frontmatter: dict[str, Any], body: str) -> str:
    """Serialize YAML frontmatter and body back to standard SKILL.md text."""
    fm_text = yaml.safe_dump(frontmatter, sort_keys=False, allow_unicode=True).strip()
    body_clean = body.lstrip("\r\n")
    return f"---\n{fm_text}\n---\n\n{body_clean}"


def iter_skill_files(skill_dir: Path) -> list[Path]:
    """Return sorted relative file paths inside a Skill directory, ignoring junk."""
    ignored_dirs = {"__pycache__", ".git", ".pytest_cache", ".skill-dgm"}
    files: list[Path] = []
    for path in skill_dir.rglob("*"):
        if path.is_symlink():
            raise ValueError(f"Symbolic links are unsupported in Skills: {path.relative_to(skill_dir)}")
        if not path.is_file():
            continue
        rel = path.relative_to(skill_dir)
        if any(part in ignored_dirs for part in rel.parts):
            continue
        if rel.name.endswith(".pyc") or rel.name == ".DS_Store":
            continue
        files.append(rel)
    files.sort(key=lambda p: p.as_posix())
    return files


def compute_skill_sha256(skill_dir: Path) -> str:
    """Compute a deterministic content hash over all files in a Skill directory."""
    hasher = hashlib.sha256()
    for rel in iter_skill_files(skill_dir):
        hasher.update(rel.as_posix().encode("utf-8"))
        hasher.update(b"\x00")
        raw = (skill_dir / rel).read_bytes().replace(b"\r\n", b"\n")
        hasher.update(raw)
        hasher.update(b"\x00")
    return hasher.hexdigest()


def load_skill_snapshot(
    skill_dir: Path,
    *,
    parent_shas: tuple[str, ...] = (),
    role: SkillRole = SkillRole.TARGET,
) -> SkillSnapshot:
    """Inspect a standard Skill directory and construct an immutable SkillSnapshot."""
    skill_md_path = skill_dir / "SKILL.md"
    if not skill_md_path.is_file():
        raise FileNotFoundError(f"Missing SKILL.md in {skill_dir}")

    text = skill_md_path.read_text(encoding="utf-8")
    frontmatter, _ = parse_skill_md(text)
    name = str(frontmatter.get("name", skill_dir.name))
    description = str(frontmatter.get("description", "")).strip()

    files = iter_skill_files(skill_dir)
    script_count = sum(1 for f in files if f.parts and f.parts[0] == "scripts")
    reference_count = sum(1 for f in files if f.parts and f.parts[0] == "references")

    stats = SkillStats(
        skill_md_lines=len(text.splitlines()),
        description_tokens_est=estimate_tokens(description),
        script_count=script_count,
        reference_count=reference_count,
        total_files=len(files),
    )

    return SkillSnapshot(
        sha256=compute_skill_sha256(skill_dir),
        name=name,
        description=description,
        role=role,
        parent_shas=parent_shas,
        stats=stats,
    )


def copy_skill_clean(src: Path, dst: Path) -> None:
    """Copy a Skill directory cleanly without temporary/cache pollution."""
    if dst.exists():
        shutil.rmtree(dst)
    dst.mkdir(parents=True, exist_ok=True)
    for rel in iter_skill_files(src):
        target = dst / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(src / rel, target)


def diff_skill_dirs(parent_dir: Path, child_dir: Path) -> tuple[list[str], int]:
    """Return (changed_relative_paths, skill_md_line_delta) between two Skill dirs."""
    parent_files = {p.as_posix(): (parent_dir / p).read_bytes() for p in iter_skill_files(parent_dir)}
    child_files = {p.as_posix(): (child_dir / p).read_bytes() for p in iter_skill_files(child_dir)}
    all_keys = sorted(set(parent_files) | set(child_files))
    changed = [k for k in all_keys if parent_files.get(k) != child_files.get(k)]

    p_lines = len((parent_dir / "SKILL.md").read_text(encoding="utf-8").splitlines()) if (parent_dir / "SKILL.md").exists() else 0
    c_lines = len((child_dir / "SKILL.md").read_text(encoding="utf-8").splitlines()) if (child_dir / "SKILL.md").exists() else 0
    return changed, c_lines - p_lines


def export_skill(src: Path, dst: Path, expected_hash: str, *, overwrite: bool = False) -> None:
    """Publish a verified snapshot, keeping the previous destination until staging succeeds."""
    if dst.is_symlink():
        raise ValueError("Export destination must not be a symbolic link.")
    src, dst = src.resolve(), dst.resolve()
    if src.is_relative_to(dst) or dst.is_relative_to(src):
        raise ValueError("Export source and destination overlap.")
    if dst.exists() and (not dst.is_dir() or (not overwrite and any(dst.iterdir()))):
        raise ValueError("Export requires an empty destination or --overwrite for a directory.")
    dst.parent.mkdir(parents=True, exist_ok=True)
    staging = Path(tempfile.mkdtemp(prefix=".skill-export-", dir=dst.parent))
    candidate, backup = staging / "new", staging / "previous"
    try:
        copy_skill_clean(src, candidate)
        if compute_skill_sha256(candidate) != expected_hash or not (candidate / "SKILL.md").is_file():
            raise ValueError("Exported snapshot failed integrity verification.")
        if overwrite and dst.exists():
            dst.rename(backup)
        try:
            candidate.rename(dst)
        except OSError:
            if backup.exists():
                backup.rename(dst)
            raise
    finally:
        # Keep the recovery copy if restoring it failed.
        if not backup.exists() or not candidate.exists():
            shutil.rmtree(staging)
