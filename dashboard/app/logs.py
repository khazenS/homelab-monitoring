"""Logs page: login, search and live stream on top of VictoriaLogs."""
import hashlib
import hmac
import json
import re
import threading
import time
import urllib.parse
import urllib.request

LEVELS = ("error", "warn", "info", "debug")
RANGES = {"15m": 900, "1h": 3600, "6h": 21600, "24h": 86400, "7d": 604800}
PAGE = 200
BARS = 60
STREAM_WINDOW = 60  # seconds; a log may arrive this late and still show up live
STREAM_LIMIT = 500
TIMESTAMP = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d{1,9})?Z")


class BadRequest(Exception):
    pass


def quote(value):
    """Quote a string for LogsQL."""
    return json.dumps(str(value), ensure_ascii=False)


def build_filter(params):
    """Turn the page's filters into LogsQL. Everything the user types ends up inside quotes."""
    parts = []
    for name in ("group", "app"):
        if params.get(name):
            parts.append(f"{name}:={quote(params[name])}")
    levels = [x for x in params.get("level", "").split(",") if x]
    if any(x not in LEVELS for x in levels):
        raise BadRequest("unknown level")
    if levels:
        parts.append(f"level:in({','.join(levels)})")
    for word in params.get("q", "")[:200].split():
        parts.append(f"_msg:~{quote('(?i)' + re.escape(word))}")
    if params.get("before"):
        if not TIMESTAMP.fullmatch(params["before"]):
            raise BadRequest("bad timestamp")
        parts.append(f"_time:<{params['before']}")
    return " ".join(parts) or "*"


def time_range(params, now):
    """Explicit start and end (a clicked bar), otherwise the last N minutes."""
    if params.get("start") and params.get("end"):
        try:
            start, end = int(params["start"]), int(params["end"])
        except ValueError:
            raise BadRequest("bad time range") from None
        if not 0 < end - start <= RANGES["7d"]:
            raise BadRequest("bad time range")
        return start, end
    if params.get("range", "1h") not in RANGES:
        raise BadRequest("unknown range")
    return now - RANGES[params.get("range", "1h")], now + 1


def log_key(row):
    return row.get("_time"), row.get("_stream_id"), row.get("_msg")


class Logs:
    def __init__(self, url):
        self.url = url.rstrip("/")

    def _post(self, path, **params):
        body = urllib.parse.urlencode(params).encode()
        with urllib.request.urlopen(f"{self.url}/select/logsql/{path}", data=body, timeout=10) as response:
            return response.read()

    def query(self, query, start, end):
        lines = self._post("query", query=query, start=start, end=end).splitlines()
        return [json.loads(line) for line in lines if line]

    def newest(self, where, start, end, limit):
        return self.query(f"{where} | sort by (_time desc) limit {limit}", start, end)

    def search(self, params, now):
        where, (start, end) = build_filter(params), time_range(params, now)
        found = {"logs": self.newest(where, start, end, PAGE), "page": PAGE}
        if params.get("before"):
            return found
        step = max(1, (end - start) // BARS)
        hits = json.loads(self._post("hits", query=where, start=start, end=end, step=f"{step}s", field="level"))["hits"]
        apps = self.query("* | stats by (group, app) count() total, count() if (level:=error) errors", start, end)
        return {**found, "hits": hits, "step": step, "start": start, "end": end,
                "apps": sorted(({"group": a.get("group", ""), "app": a.get("app", ""), "errors": int(a["errors"])}
                                for a in apps), key=lambda a: (a["group"], a["app"]))}

    def follow(self, params):
        """Yield lists of new logs, oldest first. An empty list means nothing new."""
        where, seen = build_filter({**params, "before": ""}), set()
        while True:
            now = time.time()
            rows = self.newest(where, int(now) - STREAM_WINDOW, int(now) + 2, STREAM_LIMIT)
            yield [row for row in reversed(rows) if log_key(row) not in seen]
            seen = {log_key(row) for row in rows}
            time.sleep(1)

    def summary(self):
        """Counts for the main page, without any log text."""
        now = int(time.time())
        row = self.query("* | stats count() total, count() if (level:=error) errors", now - 3600, now + 1)[0]
        return {"total": int(row["total"]), "errors": int(row["errors"])}


class Login:
    """One shared password. The cookie is signed with it, so changing the password logs everyone out."""
    DAYS = 30
    TRIES, LOCK = 5, 60

    def __init__(self, password):
        self.password = password.encode()
        self.key = hashlib.scrypt(self.password, salt=b"homelab-logs", n=2 ** 14, r=8, p=1)
        self.failures = []
        self.lock = threading.Lock()

    def _sign(self, expires):
        return hmac.new(self.key, str(expires).encode(), hashlib.sha256).hexdigest()

    def attempt(self, password, now):
        """Return a token, None for a wrong password, or raise PermissionError after too many tries."""
        with self.lock:
            self.failures = [t for t in self.failures if now - t < self.LOCK]
            if len(self.failures) >= self.TRIES:
                raise PermissionError
            if not hmac.compare_digest(password.encode(), self.password):
                self.failures.append(now)
                return None
        return self._token(now)

    def _token(self, now):
        expires = int(now) + self.DAYS * 86400
        return f"{expires}.{self._sign(expires)}"

    def renew(self, token, now):
        """A new token when a valid one is over a day old, so a screen that is always on stays logged in."""
        left = int(token.partition(".")[0]) - now
        return self._token(now) if left < (self.DAYS - 1) * 86400 else None

    def valid(self, token, now):
        expires, _, signature = (token or "").partition(".")
        return (expires.isascii() and expires.isdigit() and int(expires) > now
                and hmac.compare_digest(signature.encode(), self._sign(int(expires)).encode()))
