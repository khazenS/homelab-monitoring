import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "dashboard"))

from app.logs import BadRequest, Login, build_filter, time_range  # noqa: E402

NOW = 1_800_000_000


class Filter(unittest.TestCase):
    def test_no_filters_match_everything(self):
        self.assertEqual(build_filter({}), "*")

    def test_all_filters(self):
        self.assertEqual(build_filter({"group": "apps", "app": "web", "level": "error,warn", "q": "time out"}),
                         'group:="apps" app:="web" level:in(error,warn) _msg:~"(?i)time" _msg:~"(?i)out"')

    def test_search_text_cannot_leave_the_quotes(self):
        self.assertEqual(build_filter({"q": '"|delete'}), r'_msg:~"(?i)\"\\|delete"')
        self.assertEqual(build_filter({"app": 'x" or *'}), r'app:="x\" or *"')

    def test_unknown_values_are_rejected(self):
        for params in ({"level": "error) or *"}, {"before": "now or *"}):
            with self.assertRaises(BadRequest):
                build_filter(params)


class Range(unittest.TestCase):
    def test_last_hour_is_the_default(self):
        self.assertEqual(time_range({}, NOW), (NOW - 3600, NOW + 1))

    def test_selected_time(self):
        self.assertEqual(time_range({"start": "100", "end": "160"}, NOW), (100, 160))

    def test_bad_values(self):
        for params in ({"range": "9y"}, {"start": "a", "end": "b"}, {"start": "5", "end": "5"}, {"start": "0", "end": "999999999"}):
            with self.assertRaises(BadRequest):
                time_range(params, NOW)


class Cookie(unittest.TestCase):
    def setUp(self):
        self.login = Login("right")

    def test_right_password(self):
        token = self.login.attempt("right", NOW)
        self.assertTrue(self.login.valid(token, NOW))
        self.assertTrue(Login("right").valid(token, NOW), "a restart keeps people logged in")
        self.assertFalse(self.login.valid(token, NOW + 31 * 86400), "expired")
        self.assertFalse(Login("changed").valid(token, NOW), "a new password logs everyone out")

    def test_renewed_when_over_a_day_old(self):
        token = self.login.attempt("right", NOW)
        self.assertIsNone(self.login.renew(token, NOW + 3600))
        later = NOW + 29 * 86400
        self.assertTrue(self.login.valid(self.login.renew(token, later), later + 29 * 86400))

    def test_forged_cookies(self):
        token = self.login.attempt("right", NOW)
        for forged in ("", None, "x", f"{NOW * 2}.{token.split('.')[1]}", token + "é", "²." + token):
            self.assertFalse(self.login.valid(forged, NOW))

    def test_lock_after_five_wrong_passwords(self):
        for _ in range(5):
            self.assertIsNone(self.login.attempt("wrong", NOW))
        with self.assertRaises(PermissionError):
            self.login.attempt("right", NOW)
        self.assertTrue(self.login.attempt("right", NOW + 61))


if __name__ == "__main__":
    unittest.main()
