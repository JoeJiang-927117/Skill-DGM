import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from migrate_config import migrate_payload


class TestMigrateConfig(unittest.TestCase):
    def test_v1_to_v2_migration(self) -> None:
        v1 = {
            "service": "billing",
            "host": "0.0.0.0",
            "port": "9000",
            "debug": "true",
            "tags": ["prod", "api", "prod", " "],
        }
        v2 = migrate_payload(v1)
        self.assertEqual(v2["schema_version"], 2)
        self.assertIs(v2["debug"], True)
        self.assertEqual(v2["server"], {"host": "0.0.0.0", "port": 9000})
        self.assertEqual(v2["tags"], ["api", "prod"])


if __name__ == "__main__":
    unittest.main()
