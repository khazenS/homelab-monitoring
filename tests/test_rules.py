import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "dashboard"))

from app import config  # noqa: E402
from app.host import disk_health  # noqa: E402
from app.influx import quote  # noqa: E402
from app.network import find_outage, hourly  # noqa: E402
from app.services import backup_status  # noqa: E402

NOW = 1_000_000


class Outage(unittest.TestCase):
    def test_single_lost_probe_is_not_an_outage(self):
        self.assertEqual(find_outage([100, 500], NOW), {"start": None})

    def test_two_lost_probes_in_a_row_are(self):
        self.assertEqual(find_outage([100, 500, 510], NOW), {"start": 500, "duration": 20, "ongoing": False})

    def test_ongoing(self):
        self.assertTrue(find_outage([NOW - 20, NOW - 10], NOW)["ongoing"])


class Hourly(unittest.TestCase):
    def test_missing_hours_are_none(self):
        hour = NOW // 3600 * 3600
        values = hourly([(hour, 100), (hour - 3600, 50)], NOW)
        self.assertEqual((len(values), values[-1], values[-2], values[0]), (24, 100, 50, None))


class Disk(unittest.TestCase):
    def test_healthy(self):
        self.assertEqual(disk_health({"passed": 1, "used": 4, "spare": 100})["state"], "ok")
        self.assertEqual(disk_health({"passed": 1, "used": None, "realloc": 0})["state"], "ok")

    def test_worn_nvme(self):
        self.assertEqual(disk_health({"passed": 1, "used": 85, "spare": 100})["state"], "warn")

    def test_pending_sectors_are_bad_even_if_smart_passed(self):
        self.assertEqual(disk_health({"passed": 1, "pending": 2}), {"state": "bad", "detail": "2 errors"})

    def test_smart_failed(self):
        self.assertEqual(disk_health({"passed": 0})["state"], "bad")


class Backup(unittest.TestCase):
    def test_monitor_decides(self):
        self.assertEqual(backup_status(0, NOW, 3, NOW), 0)

    def test_age_decides_without_a_monitor(self):
        self.assertEqual(backup_status(None, NOW - 3600, 3, NOW), 1)
        self.assertEqual(backup_status(None, NOW - 4 * 3600, 3, NOW), 0)

    def test_unknown(self):
        self.assertIsNone(backup_status(None, None, 3, NOW))


class Setup(unittest.TestCase):
    def test_quote_escapes(self):
        self.assertEqual(quote("a'b"), r"'a\'b'")

    def test_example_config_loads(self):
        loaded = config.load(ROOT / "config.example.toml")
        self.assertEqual(len(loaded["backups"]), 4)


if __name__ == "__main__":
    unittest.main()
