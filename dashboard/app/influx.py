"""Small InfluxDB 1.x client."""
import base64
import json
import time
import urllib.parse
import urllib.request


def quote(value):
    """Quote a tag value for InfluxQL."""
    return "'" + str(value).replace("\\", "\\\\").replace("'", "\\'") + "'"


class Influx:
    def __init__(self, url, db, user="", password=""):
        self.url = f"{url}/query?db={urllib.parse.quote(db)}&epoch=s"
        self.auth = base64.b64encode(f"{user}:{password}".encode()).decode() if user else None
        self.last_ok = 0

    def query(self, queries):
        """Run {name: query} in one request and return {name: [series]}."""
        body = urllib.parse.urlencode({"q": ";".join(queries.values())}).encode()
        request = urllib.request.Request(self.url, data=body)
        if self.auth:
            request.add_header("Authorization", "Basic " + self.auth)
        with urllib.request.urlopen(request, timeout=8) as response:
            results = json.load(response)["results"]
        self.last_ok = time.time()
        out = {}
        for name, result in zip(queries, results):
            if "error" in result:
                print(f"influx query {name}: {result['error']}", flush=True)
            out[name] = result.get("series", [])
        return out


def last(series):
    """Last value of the first series, or None."""
    return series[0]["values"][-1][1] if series else None


def points(series, limit=36):
    """Values of the first series, oldest first."""
    if not series:
        return []
    return [row[1] for row in series[0]["values"] if row[1] is not None][-limit:]


def rates(series):
    """Like points, without the newest value: its interval is not complete yet, so a rate from it is too low."""
    return points(series)[:-1]


def first_row(series):
    """First row as {column: value}."""
    return dict(zip(series[0]["columns"], series[0]["values"][0])) if series else {}
