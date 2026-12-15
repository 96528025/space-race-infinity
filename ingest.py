"""Persist the 32-tick stream to stream.jsonl forever."""
import json, time, os, sr
HERE = os.path.dirname(os.path.abspath(__file__))
cur = 0
cf = os.path.join(HERE, ".cursor")
if os.path.exists(cf): cur = int(open(cf).read() or 0)
back = 0.5
while True:
    try:
        s, d = sr.get(f"/v1/company/stream?after_seq={cur}&limit=1000")
        if s != 200: raise RuntimeError(str(s))
        if d.get("latest_seq", 0) < cur: cur = 0; continue
        with open(os.path.join(HERE, "stream.jsonl"), "a") as f:
            for p in d.get("packets", []):
                f.write(json.dumps(p) + "\n"); cur = max(cur, p["seq"])
        open(cf, "w").write(str(cur)); back = 0.5
        if not d.get("has_more"): time.sleep(2.5)
    except Exception as e:
        time.sleep(back); back = min(5.0, back * 2)
