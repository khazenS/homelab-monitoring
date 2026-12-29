"""Pi-hole v6 API client. Logs in with an app password and renews the session when it expires."""
import json
import urllib.error
import urllib.request


class PiHole:
    def __init__(self, url, password):
        self.url = url
        self.password = password
        self.session = ""

    def _get(self, path):
        request = urllib.request.Request(self.url + path, headers={"sid": self.session})
        with urllib.request.urlopen(request, timeout=6) as response:
            return json.load(response)

    def _login(self):
        request = urllib.request.Request(self.url + "/api/auth", data=json.dumps({"password": self.password}).encode(),
                                         headers={"Content-Type": "application/json"})
        with urllib.request.urlopen(request, timeout=6) as response:
            self.session = json.load(response)["session"]["sid"]

    def get(self, path):
        try:
            return self._get(path)
        except urllib.error.HTTPError as error:
            if error.code != 401:
                raise
        self._login()
        return self._get(path)

    def summary(self):
        stats = self.get("/api/stats/summary")
        queries, gravity = stats["queries"], stats["gravity"]
        history = self.get("/api/history")["history"][-144:]
        domains = self.get("/api/stats/top_domains?blocked=true&count=1")["domains"]
        clients = self.get("/api/stats/top_clients?count=1")["clients"]
        return {
            "blocking": self.get("/api/dns/blocking")["blocking"] == "enabled",
            "total": queries["total"], "blocked": queries["blocked"], "blocked_pct": queries["percent_blocked"],
            "cached": queries["cached"], "forwarded": queries["forwarded"], "unique": queries["unique_domains"],
            "clients": stats["clients"]["active"], "clients_total": stats["clients"]["total"],
            "list_size": gravity["domains_being_blocked"], "list_updated": gravity["last_update"],
            "history": {"total": [h["total"] for h in history], "blocked": [h["blocked"] for h in history]},
            "top_domain": {"name": domains[0]["domain"], "count": domains[0]["count"]} if domains else None,
            "top_client": {"name": clients[0]["ip"], "count": clients[0]["count"]} if clients else None,
        }
