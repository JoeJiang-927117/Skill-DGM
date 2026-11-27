"""Tests for OpenAICompatibleRunner, LLMMutator, ClaudeCodeRunner parser, and SVG report."""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from typing import Any
from unittest.mock import patch

from skill_dgm.cli import main as cli_main
from skill_dgm.evolver.llm_mutator import LLMMutator
from skill_dgm.models import FailureDigest, SkillUsage, TaskSpec
from skill_dgm.runners.cli_adapters import parse_claude_stream_json
from skill_dgm.runners.openai_compat import OpenAICompatibleRunner
from skill_dgm.skill.package import copy_skill_clean, load_skill_snapshot

REPO_ROOT = Path(__file__).resolve().parents[1]
DEMO_SKILL = REPO_ROOT / "examples" / "csv-cleaner-skill"
DEMO_BENCH = REPO_ROOT / "examples" / "csv-cleaner-bench" / "bench.yaml"


class _FakeHTTPResponse:
    def __init__(self, payload: dict[str, Any]) -> None:
        self._body = json.dumps(payload).encode("utf-8")

    def read(self) -> bytes:
        return self._body

    def __enter__(self) -> _FakeHTTPResponse:
        return self

    def __exit__(self, *args: Any) -> None:
        return None


class TestLLMAndReport(unittest.TestCase):
    def test_openai_compatible_runner_tool_loop(self) -> None:
        responses = [
            {
                "choices": [
                    {
                        "message": {
                            "role": "assistant",
                            "content": "Writing clean.csv.",
                            "tool_calls": [
                                {
                                    "id": "call_1",
                                    "type": "function",
                                    "function": {
                                        "name": "write_file",
                                        "arguments": json.dumps(
                                            {"path": "clean.csv", "content": "name\nAlice\n"}
                                        ),
                                    },
                                }
                            ],
                        }
                    }
                ],
                "usage": {"prompt_tokens": 500, "completion_tokens": 100},
            },
            {
                "choices": [{"message": {"role": "assistant", "content": "All done."}}],
                "usage": {"prompt_tokens": 600, "completion_tokens": 20},
            },
        ]
        sent_requests: list[tuple[str, dict[str, Any]]] = []

        def _fake_urlopen(req: Any, timeout: int = 120) -> _FakeHTTPResponse:
            sent_requests.append((req.full_url, json.loads(req.data.decode("utf-8"))))
            return _FakeHTTPResponse(responses.pop(0))

        with patch("urllib.request.urlopen", side_effect=_fake_urlopen), tempfile.TemporaryDirectory() as tmp:
            ws = Path(tmp) / "ws"
            ws.mkdir()
            (ws / "raw.csv").write_text("name\nAlice\n", encoding="utf-8")

            runner = OpenAICompatibleRunner(
                base_url="https://api.example.local/v1", api_key="test-key", model="mock-gpt"
            )
            task = TaskSpec(id="t1", prompt="Clean raw.csv into clean.csv")
            traj = runner.run_task(
                skill_dir=DEMO_SKILL,
                skill_sha256="abc12345" * 8,
                task=task,
                workspace_dir=ws,
            )
            self.assertEqual(traj.status, "completed")
            self.assertTrue(traj.skill_usage.skill_md_read)
            self.assertEqual(traj.metrics.input_tokens, 1100)
            self.assertEqual(traj.metrics.output_tokens, 120)
            self.assertGreater(traj.metrics.cost_usd, 0.0)
            self.assertEqual((ws / "clean.csv").read_text(encoding="utf-8"), "name\nAlice\n")
            self.assertEqual(sent_requests[0][0], "https://api.example.local/v1/chat/completions")

    def test_llm_mutator_scriptify_negative_memory_and_path_guard(self) -> None:
        plan = {
            "operator": "SCRIPTIFY",
            "blast_radius": "single_script",
            "root_cause": "Inline transform missed date formatting.",
            "hypothesis": "Add deterministic scripts/fix.py helper.",
            "file_updates": {
                "scripts/fix.py": "print('fixed')\n",
                "SKILL.md": "---\nname: csv-cleaner\ndescription: Clean CSV files.\n---\n\nRun `scripts/fix.py`.\n",
            },
        }
        received: list[dict[str, Any]] = []

        def _fake_urlopen(req: Any, timeout: int = 120) -> _FakeHTTPResponse:
            received.append(json.loads(req.data.decode("utf-8")))
            return _FakeHTTPResponse(
                {
                    "choices": [
                        {
                            "message": {
                                "role": "assistant",
                                "content": f"```json\n{json.dumps(plan)}\n```",
                            }
                        }
                    ],
                    "usage": {"prompt_tokens": 800, "completion_tokens": 200},
                }
            )

        with patch("urllib.request.urlopen", side_effect=_fake_urlopen), tempfile.TemporaryDirectory() as tmp:
            cand = Path(tmp) / "cand"
            copy_skill_clean(DEMO_SKILL, cand)
            snap = load_skill_snapshot(DEMO_SKILL)
            digest = FailureDigest(
                task_id="t1",
                prompt="Clean dates",
                robust_score=0.0,
                lift_vs_baseline=0.0,
                is_flaky=False,
                skill_usage=SkillUsage(skill_md_read=True),
                failed_graders=["Missing 2024-03-05"],
            )
            mutator = LLMMutator(base_url="https://api.example.local/v1", api_key="k", model="m")
            proposal = mutator.propose(
                parent_dir=DEMO_SKILL,
                candidate_dir=cand,
                parent_snapshot=snap,
                digests=[digest],
                negative_lessons=["Do not strip emojis when decoding UTF-8"],
            )
            self.assertIsNotNone(proposal)
            assert proposal is not None
            self.assertEqual(proposal.operator.value, "SCRIPTIFY")
            self.assertTrue((cand / "scripts" / "fix.py").is_file())
            self.assertIn("Do not strip emojis", json.dumps(received[0]))

    def test_claude_stream_json_parser(self) -> None:
        stream = "\n".join(
            [
                json.dumps(
                    {
                        "type": "assistant",
                        "message": {
                            "content": [
                                {"type": "text", "text": "Inspecting SKILL.md"},
                                {"type": "tool_use", "name": "Read", "input": {"path": "SKILL.md"}},
                                {
                                    "type": "tool_use",
                                    "name": "Bash",
                                    "input": {
                                        "command": "python scripts/normalize_csv.py raw.csv clean.csv"
                                    },
                                },
                            ]
                        },
                    }
                ),
                json.dumps(
                    {
                        "type": "result",
                        "total_cost_usd": 0.023,
                        "usage": {"input_tokens": 900, "output_tokens": 180},
                    }
                ),
            ]
        )
        traj = parse_claude_stream_json(
            stream,
            skill_sha256="1" * 64,
            task_id="t1",
            model_name="claude-sonnet-4-6",
            elapsed_ms=1200,
        )
        self.assertTrue(traj.skill_usage.skill_md_read)
        self.assertEqual(len(traj.skill_usage.scripts_executed), 1)
        self.assertAlmostEqual(traj.metrics.cost_usd, 0.023)
        self.assertEqual(traj.metrics.input_tokens, 900)

    def test_cli_svg_report_generation(self) -> None:
        with tempfile.TemporaryDirectory() as tmp:
            state_dir = Path(tmp) / ".skill-dgm"
            svg_out = Path(tmp) / "evolution.svg"
            self.assertEqual(
                cli_main(
                    [
                        "evolve",
                        str(DEMO_SKILL),
                        "--bench",
                        str(DEMO_BENCH),
                        "--runner",
                        "mock",
                        "--generations",
                        "3",
                        "--state-dir",
                        str(state_dir),
                    ]
                ),
                0,
            )
            self.assertEqual(
                cli_main(["report", "--state-dir", str(state_dir), "-o", str(svg_out)]),
                0,
            )
            svg = svg_out.read_text(encoding="utf-8")
            self.assertIn("<svg", svg)
            self.assertIn("Skill-DGM Evolution Curve", svg)
            self.assertIn("csv-cleaner", svg)


if __name__ == "__main__":
    unittest.main()
