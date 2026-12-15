"""Tiny Space Race client. Token read from .token (never printed)."""
import json, os, sys, urllib.request, gzip, time
BASE = "https://space-race.durableintel.com"
HERE = os.path.dirname(os.path.abspath(__file__))
TOKEN = open(os.path.join(HERE, ".token")).read().strip()

def call(method, path, body=None, timeout=60):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(BASE + path, data=data, method=method)
    req.add_header("Authorization", "Bearer " + TOKEN)
    req.add_header("Accept-Encoding", "gzip")
    if data: req.add_header("Content-Type", "application/json")
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            raw = r.read()
            if r.headers.get("Content-Encoding") == "gzip": raw = gzip.decompress(raw)
            return r.status, json.loads(raw) if raw else None
    except urllib.error.HTTPError as e:
        raw = e.read()
        if e.headers.get("Content-Encoding") == "gzip": raw = gzip.decompress(raw)
        try: return e.code, json.loads(raw)
        except Exception: return e.code, raw.decode(errors="replace")

def get(path): return call("GET", path)
def post(path, body): return call("POST", path, body)
def act(actions, key=None):
    b = {"actions": actions}
    if key: b["idempotency_key"] = key
    return post("/v1/company/actions", b)

if __name__ == "__main__":
    m, p = sys.argv[1], sys.argv[2]
    b = json.loads(sys.argv[3]) if len(sys.argv) > 3 else None
    s, d = call(m, p, b)
    print(s); print(json.dumps(d, indent=1)[:int(os.environ.get("MAX", "6000"))])
