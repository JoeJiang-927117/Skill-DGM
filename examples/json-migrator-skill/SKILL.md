---
name: json-config-migrator
description: Migrate legacy v1 JSON configuration files into validated v2 schema format.
---

# JSON Config Migrator Skill

## Workflow
1. Read `config_v1.json` from the workspace.
2. Transform fields into `config_v2.json`:
   - Set `"schema_version": 2`.
   - Move top-level `"host"` and `"port"` into `"server": {"host": ..., "port": int(port)}`.
   - Convert string booleans (`"true"`, `"false"`) in `"debug"` into native JSON booleans.
3. Run `python scripts/migrate_config.py config_v1.json config_v2.json` to ensure deterministic output.
