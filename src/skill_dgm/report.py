"""Visual SVG & Markdown evolution report generator (`skill-dgm report`)."""

from __future__ import annotations

import json
from html import escape
from pathlib import Path

from skill_dgm.archive.store import ArchiveStore


def render_evolution_svg(archive: ArchiveStore) -> str:
    """Render a clean, self-contained dark-theme SVG evolution chart from the Archive."""
    nodes = archive.load_nodes()
    mutations = archive.load_mutations()
    best = archive.best_node()

    width, height = 860, 340
    pad_left, pad_right, pad_top, pad_bottom = 68, 40, 68, 64
    plot_w = width - pad_left - pad_right
    plot_h = height - pad_top - pad_bottom

    ledger = archive.state_dir / "costs.jsonl"
    if ledger.exists():
        with ledger.open(encoding="utf-8") as stream:
            total_cost = sum(json.loads(line)["cost_usd"] for line in stream)
        cost_label = "Estimated run costs"
    elif (archive.state_dir / "experiment.json").exists():
        total_cost = 0.0
        cost_label = "Estimated run costs"
    else:
        total_cost = sum(m.cost_usd for m in mutations)
        cost_label = "Legacy mutation costs"

    if not nodes:
        return (
            f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" '
            f'width="{width}" height="{height}">'
            f'<rect width="{width}" height="{height}" rx="14" fill="#0B1120"/>'
            f'<text x="{width // 2}" y="{height // 2}" text-anchor="middle" fill="#94A3B8" '
            f'font-family="sans-serif" font-size="16">No snapshots in archive yet. {cost_label}: ${total_cost:.4f}</text></svg>'
        )

    skill_name = escape(nodes[0].snapshot.name)
    best_fit = f"{best.fitness:.3f}" if best else "N/A"
    best_lines = best.snapshot.stats.skill_md_lines if best else "N/A"
    accepted = sum(1 for m in mutations if m.outcome.verdict == "accepted")
    def _x(idx: int) -> float:
        if len(nodes) == 1:
            return pad_left + plot_w / 2
        return pad_left + (idx / (len(nodes) - 1)) * plot_w

    def _y(score: float) -> float:
        clamped = max(0.0, min(1.0, score))
        return pad_top + (1.0 - clamped) * plot_h

    fit_pts = " ".join(f"{_x(i):.1f},{_y(n.fitness):.1f}" for i, n in enumerate(nodes))
    task_pts = " ".join(f"{_x(i):.1f},{_y(n.mean_task_score):.1f}" for i, n in enumerate(nodes))

    grid_lines: list[str] = []
    for tick in [0.0, 0.25, 0.5, 0.75, 1.0]:
        y = _y(tick)
        grid_lines.append(
            f'<line x1="{pad_left}" y1="{y:.1f}" x2="{width - pad_right}" y2="{y:.1f}" '
            f'stroke="#1E293B" stroke-dasharray="4 4"/>'
            f'<text x="{pad_left - 10}" y="{y + 4:.1f}" text-anchor="end" '
            f'fill="#64748B" font-size="11">{tick:.2f}</text>'
        )

    circles: list[str] = []
    for i, node in enumerate(nodes):
        cx, cy = _x(i), _y(node.fitness)
        is_best = best is not None and node.snapshot.sha256 == best.snapshot.sha256
        r = 7 if is_best else 5
        fill = "#34D399" if is_best else "#38BDF8"
        label = f"G{node.generation} ({node.snapshot.stats.skill_md_lines}L)"
        circles.append(
            f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="{r}" fill="{fill}" stroke="#0B1120" stroke-width="2"/>'
            f'<text x="{cx:.1f}" y="{height - pad_bottom + 20}" text-anchor="middle" '
            f'fill="#94A3B8" font-size="10.5">{escape(label)}</text>'
            f'<text x="{cx:.1f}" y="{cy - 11:.1f}" text-anchor="middle" '
            f'fill="{fill}" font-size="10.5" font-weight="600">{node.fitness:.3f}</text>'
        )

    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {width} {height}" width="{width}" height="{height}" role="img" aria-label="Skill-DGM Evolution Report">
  <rect width="{width}" height="{height}" rx="14" fill="#0B1120"/>
  <rect x="1" y="1" width="{width - 2}" height="{height - 2}" rx="13" fill="none" stroke="#1E293B" stroke-width="2"/>
  <g font-family="ui-sans-serif, system-ui, -apple-system, Segoe UI, Roboto, sans-serif">
    <text x="{pad_left}" y="32" fill="#F8FAFC" font-size="18" font-weight="700">Skill-DGM Evolution Curve — {skill_name}</text>
    <text x="{pad_left}" y="52" fill="#94A3B8" font-size="12">Best Fitness: {best_fit}  ·  Best SKILL.md: {best_lines} lines  ·  Accepted Mutations: {accepted}/{len(mutations)}  ·  {cost_label}: ${total_cost:.4f}</text>
    {"".join(grid_lines)}
    <polyline fill="none" stroke="#818CF8" stroke-width="2" stroke-dasharray="6 4" points="{task_pts}"/>
    <polyline fill="none" stroke="#38BDF8" stroke-width="3" points="{fit_pts}"/>
    {"".join(circles)}
    <rect x="{width - 260}" y="18" width="12" height="4" rx="2" fill="#38BDF8"/>
    <text x="{width - 242}" y="24" fill="#CBD5E1" font-size="11">Fitness</text>
    <rect x="{width - 175}" y="18" width="12" height="4" rx="2" fill="#818CF8"/>
    <text x="{width - 157}" y="24" fill="#CBD5E1" font-size="11">Task Score</text>
    <circle cx="{width - 78}" cy="20" r="4" fill="#34D399"/>
    <text x="{width - 68}" y="24" fill="#34D399" font-size="11">Best</text>
  </g>
</svg>
'''


def write_report(archive: ArchiveStore, output_path: Path) -> Path:
    svg = render_evolution_svg(archive)
    output_path.parent.mkdir(parents=True, exist_ok=True)
    output_path.write_text(svg, encoding="utf-8")
    return output_path
