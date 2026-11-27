"""Continuous-score structured JSON command grader for config_v2.json."""

from __future__ import annotations

import json
import sys
from pathlib import Path


def main() -> int:
    target = Path(sys.argv[1]) if len(sys.argv) > 1 else Path("config_v2.json")
    if not target.is_file():
        print(json.dumps({"score": 0.0, "reason": f"Missing {target.name}"}))
        return 1

    try:
        data = json.loads(target.read_text(encoding="utf-8"))
    except json.JSONDecodeError as exc:
        print(json.dumps({"score": 0.0, "reason": f"Invalid JSON: {exc}"}))
        return 1

    checks = [
        ("schema_version==2", data.get("schema_version") == 2),
        ("server.port is int", isinstance(data.get("server", {}).get("port"), int)),
        ("debug is bool", isinstance(data.get("debug"), bool)),
        ("tags deduplicated", data.get("tags") == sorted(set(data.get("tags", [])))),
    ]
    passed = sum(1 for _, ok in checks if ok)
    failed = [name for name, ok in checks if not ok]
    score = round(passed / len(checks), 4)
    reason = "All 4 schema checks passed" if not failed else f"Failed checks: {', '.join(failed)}"
    print(json.dumps({"score": score, "reason": reason}))
    return 0 if passed == len(checks) else 1


if __name__ == "__main__":
    raise SystemExit(main())
