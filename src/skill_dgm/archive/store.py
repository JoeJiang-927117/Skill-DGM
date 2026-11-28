"""Darwinian Archive store, DGM novelty selector, negative memory, and eval cache."""

from __future__ import annotations

import json
import math
import os
import tempfile
import uuid
import random
from pathlib import Path

from pydantic import BaseModel, Field

from skill_dgm.models import EvalReceipt, EvalSummary, MutationEvent, SkillSnapshot
from skill_dgm.skill.package import copy_skill_clean


class ArchiveNode(BaseModel):
    snapshot: SkillSnapshot
    generation: int = 0
    fitness: float = 0.0
    mean_task_score: float = 0.0
    mean_lift: float | None = None
    failed_must_pass: list[str] = Field(default_factory=list)
    must_pass_ok: bool = True
    per_task_scores: dict[str, float] = Field(default_factory=dict)
    children_count: int = 0


class ArchiveStore:
    """External zero-pollution state store under `.skill-dgm/`."""

    def __init__(self, state_dir: Path) -> None:
        self.state_dir = state_dir
        self.snapshots_dir = state_dir / "snapshots"
        self.cache_dir = state_dir / "cache"
        self.archive_file = state_dir / "archive.json"
        self.mutations_file = state_dir / "mutations.jsonl"
        self.baseline_file = state_dir / "baseline.json"

        self.snapshots_dir.mkdir(parents=True, exist_ok=True)
        self.cache_dir.mkdir(parents=True, exist_ok=True)

    def bind_experiment(self, fingerprint: str) -> None:
        manifest = self.state_dir / "experiment.json"
        if not manifest.exists():
            if self.archive_file.exists() or self.mutations_file.exists():
                raise ValueError("Legacy archive has no experiment identity. Use a new --state-dir to re-evaluate.")
            with tempfile.NamedTemporaryFile(dir=self.state_dir, mode="w", delete=False) as stream:
                json.dump({"fingerprint": fingerprint}, stream)
            try:
                os.link(stream.name, manifest)
            except FileExistsError:
                pass
            finally:
                Path(stream.name).unlink()
        if json.loads(manifest.read_text())["fingerprint"] != fingerprint:
            raise ValueError("Experiment inputs differ from this archive. Use a new --state-dir to re-evaluate.")

    def save_failed_receipt(self, receipt: EvalReceipt) -> None:
        directory = self.state_dir / "failures"
        directory.mkdir(exist_ok=True)
        (directory / f"{receipt.eval_key}-{uuid.uuid4().hex}.json").write_text(receipt.model_dump_json())

    # ---- Snapshots ---------------------------------------------------------

    def snapshot_path(self, sha256: str) -> Path:
        return self.snapshots_dir / sha256

    def save_snapshot_dir(self, skill_dir: Path, snapshot: SkillSnapshot) -> Path:
        dst = self.snapshot_path(snapshot.sha256)
        if not dst.exists():
            copy_skill_clean(skill_dir, dst)
        return dst

    # ---- Baseline ----------------------------------------------------------

    def load_baseline(self) -> dict[str, float]:
        if not self.baseline_file.is_file():
            return {}
        return json.loads(self.baseline_file.read_text(encoding="utf-8"))

    def save_baseline(self, scores: dict[str, float]) -> None:
        self.baseline_file.write_text(
            json.dumps(scores, indent=2, sort_keys=True), encoding="utf-8"
        )

    # ---- Content-Addressed Eval Cache --------------------------------------

    def get_cached_receipt(self, eval_key: str) -> EvalReceipt | None:
        path = self.cache_dir / f"{eval_key}.json"
        if not path.is_file():
            return None
        receipt = EvalReceipt.model_validate_json(path.read_text(encoding="utf-8"))
        return receipt.model_copy(update={"from_cache": True})

    def put_cached_receipt(self, receipt: EvalReceipt) -> None:
        path = self.cache_dir / f"{receipt.eval_key}.json"
        path.write_text(receipt.model_dump_json(indent=2), encoding="utf-8")

    # ---- Archive Nodes -----------------------------------------------------

    def load_nodes(self) -> list[ArchiveNode]:
        if not self.archive_file.is_file():
            return []
        raw = json.loads(self.archive_file.read_text(encoding="utf-8"))
        return [ArchiveNode.model_validate(item) for item in raw]

    def _save_nodes(self, nodes: list[ArchiveNode]) -> None:
        payload = [n.model_dump(mode="json") for n in nodes]
        self.archive_file.write_text(
            json.dumps(payload, indent=2, ensure_ascii=False), encoding="utf-8"
        )

    def get_node(self, sha256: str) -> ArchiveNode | None:
        for node in self.load_nodes():
            if node.snapshot.sha256 == sha256:
                return node
        return None

    def add_node(
        self,
        snapshot: SkillSnapshot,
        summary: EvalSummary,
        *,
        generation: int,
    ) -> ArchiveNode:
        nodes = self.load_nodes()
        for existing in nodes:
            if existing.snapshot.sha256 == snapshot.sha256:
                return existing

        # Increment children_count on parent nodes
        parent_set = set(snapshot.parent_shas)
        for existing in nodes:
            if existing.snapshot.sha256 in parent_set:
                existing.children_count += 1

        node = ArchiveNode(
            snapshot=snapshot,
            generation=generation,
            fitness=summary.fitness,
            mean_task_score=summary.mean_task_score,
            mean_lift=summary.mean_lift,
            failed_must_pass=summary.failed_must_pass,
            must_pass_ok=summary.must_pass_ok,
            per_task_scores=summary.per_task_scores,
            children_count=0,
        )
        nodes.append(node)
        self._save_nodes(nodes)
        return node

    def best_node(self) -> ArchiveNode | None:
        nodes = self.load_nodes()
        if not nodes:
            return None
        eligible = [n for n in nodes if n.must_pass_ok]
        return max(
            eligible,
            default=None,
            key=lambda n: (n.fitness, -n.snapshot.stats.skill_md_lines),
        )

    def specialist_shas(self) -> set[str]:
        """Return SHAs holding the highest score on at least one individual task."""
        nodes = self.load_nodes()
        if not nodes:
            return set()
        best_per_task: dict[str, tuple[float, list[str]]] = {}
        for node in nodes:
            for tid, score in node.per_task_scores.items():
                cur = best_per_task.get(tid)
                if cur is None or score > cur[0] + 1e-9:
                    best_per_task[tid] = (score, [node.snapshot.sha256])
                elif abs(score - cur[0]) <= 1e-9:
                    cur[1].append(node.snapshot.sha256)
        specialists: set[str] = set()
        for _, shas in best_per_task.values():
            specialists.update(shas)
        return specialists

    def select_parent(self, rng: random.Random | None = None, alpha: float = 8.0) -> ArchiveNode:
        """DGM parent selector: performance sigmoid * novelty bonus + specialist boost."""
        nodes = self.load_nodes()
        if not nodes:
            raise ValueError("Archive is empty; cannot select a parent.")
        if len(nodes) == 1:
            return nodes[0]

        gen_rng = rng or random.Random()
        mean_fit = sum(n.fitness for n in nodes) / len(nodes)
        specialists = self.specialist_shas()

        weights: list[float] = []
        for n in nodes:
            perf = 1.0 / (1.0 + math.exp(-alpha * (n.fitness - mean_fit)))
            novelty = 1.0 / (1.0 + n.children_count)
            spec_bonus = 1.25 if n.snapshot.sha256 in specialists else 1.0
            weights.append(max(1e-6, perf * novelty * spec_bonus))

        return gen_rng.choices(nodes, weights=weights, k=1)[0]

    # ---- Mutation Ledger & Negative Memory ---------------------------------

    def append_mutation(self, event: MutationEvent) -> None:
        with self.mutations_file.open("a", encoding="utf-8") as fh:
            fh.write(event.model_dump_json() + "\n")

    def load_mutations(self) -> list[MutationEvent]:
        if not self.mutations_file.is_file():
            return []
        events: list[MutationEvent] = []
        for line in self.mutations_file.read_text(encoding="utf-8").splitlines():
            if line.strip():
                events.append(MutationEvent.model_validate_json(line))
        return events

    def get_negative_lessons(self, parent_sha: str, limit: int = 5) -> list[str]:
        """Retrieve rejected mutation lessons for a parent to avoid repeating dead ends."""
        lessons: list[str] = []
        for event in reversed(self.load_mutations()):
            if parent_sha in event.parent_shas and event.outcome.verdict != "accepted":
                lesson = event.outcome.lesson_learned or (
                    f"[{event.operator.value} -> {event.outcome.verdict}] {event.diagnosis.hypothesis}"
                )
                lessons.append(lesson)
                if len(lessons) >= limit:
                    break
        return lessons

    # ---- ASCII Lineage Tree ------------------------------------------------

    def render_tree(self) -> str:
        nodes = self.load_nodes()
        if not nodes:
            return "(empty archive)"

        by_sha = {n.snapshot.sha256: n for n in nodes}
        children_map: dict[str, list[ArchiveNode]] = {sha: [] for sha in by_sha}
        roots: list[ArchiveNode] = []

        for node in nodes:
            if not node.snapshot.parent_shas:
                roots.append(node)
            else:
                primary_parent = node.snapshot.parent_shas[0]
                if primary_parent in children_map:
                    children_map[primary_parent].append(node)
                else:
                    roots.append(node)

        best = self.best_node()
        best_sha = best.snapshot.sha256 if best else None
        specialists = self.specialist_shas()
        lines: list[str] = []

        def _walk(node: ArchiveNode, prefix: str, is_last: bool) -> None:
            branch = "└── " if is_last else "├── "
            sha8 = node.snapshot.sha256[:8]
            tags: list[str] = []
            if node.snapshot.sha256 == best_sha:
                tags.append("BEST")
            if node.snapshot.sha256 in specialists:
                tags.append("SPEC")
            if not node.must_pass_ok:
                tags.append("REGRESSED")
            lift = "N/A" if node.mean_lift is None else f"{node.mean_lift:+.3f}"
            tag_str = f" [{' '.join(tags)}]" if tags else ""
            lines.append(
                f"{prefix}{branch}gen{node.generation} {sha8} "
                f"fit={node.fitness:.3f} task={node.mean_task_score:.3f} "
                f"lift={lift} lines={node.snapshot.stats.skill_md_lines} "
                f"scripts={node.snapshot.stats.script_count}{tag_str}"
            )
            kids = children_map.get(node.snapshot.sha256, [])
            next_prefix = prefix + ("    " if is_last else "│   ")
            for idx, kid in enumerate(kids):
                _walk(kid, next_prefix, idx == len(kids) - 1)

        for idx, root in enumerate(roots):
            _walk(root, "", idx == len(roots) - 1)
        return "\n".join(lines)
