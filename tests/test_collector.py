import os
import sys
import unittest
from pathlib import Path

os.environ.update(INFLUX_URL="http://localhost", INFLUX_DB="test")
sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "collector"))

import collector  # noqa: E402

METRICS = """
# HELP monitor_status Monitor Status
monitor_status{monitor_id="1",monitor_name="My site",monitor_type="http"} 1
monitor_response_time{monitor_id="1",monitor_name="My site",monitor_type="http"} 42
monitor_response_time{monitor_id="2",monitor_name="Paused",monitor_type="http"} 7
"""


class Kuma(unittest.TestCase):
    def test_metrics_become_influx_lines(self):
        self.assertEqual(collector.parse_kuma(METRICS, 100), [r"kuma,name=My\ site status=1,response_ms=42.0 100"])


if __name__ == "__main__":
    unittest.main()
