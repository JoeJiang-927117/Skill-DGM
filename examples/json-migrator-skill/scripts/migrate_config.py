"""Deterministic v1 -> v2 JSON config migrator."""

from __future__ import annotations

import json
import sys
from pathlib import Path
from typing import Any


def _to_bool(val: Any) -> bool:
    if isinstance(val, bool):
        return val
    if isinstance(val, str):
        return val.strip().lower() in {"1", "true", "yes", "on"}
    return bool(val)


def migrate_payload(data: dict[str, Any]) -> dict[str, Any]:
    return {
        "schema_version": 2,
        "service": str(data.get("service", "unnamed")),
        "debug": _to_bool(data.get("debug", False)),
        "server": {
            "host": str(data.get("host", "127.0.0.1")),
            "port": int(data.get("port", 8080)),
        },
        "tags": sorted(set(str(t).strip() for t in data.get("tags", []) if str(t).strip())),
    }


def migrate_file(src: Path, dst: Path) -> None:
    raw = json.loads(src.read_text(encoding="utf-8"))
    out = migrate_payload(raw)
    dst.write_text(json.dumps(out, indent=2, sort_keys=True) + "\n", encoding="utf-8")


if __name__ == "__main__":
    if len(sys.argv) != 3:
        raise SystemExit("Usage: migrate_config.py <config_v1.json> <config_v2.json>")
    migrate_file(Path(sys.argv[1]), Path(sys.argv[2]))
