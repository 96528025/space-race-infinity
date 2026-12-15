import json, sys, sr
def run(src, phase="ascent", payload=13.5, az=90.0, **kw):
    body = {"blueprint_id": kw.pop("bp", "bp_starter_lifter_mk1"), "phase": phase, "payload_mass_t": payload, "script": open(src).read()}
    if az is not None: body["launch_azimuth_deg"] = az
    body.update(kw)
    return sr.post("/v1/company/test-stand/flight", body)
if __name__ == "__main__":
    s, d = run(sys.argv[1], payload=float(sys.argv[2]) if len(sys.argv) > 2 else 13.5, az=float(sys.argv[3]) if len(sys.argv) > 3 else 90.0)
    json.dump(d, open("last_stand.json", "w"), indent=1)
    print(s)
    if isinstance(d, dict):
        print({k: (v if not isinstance(v, (list, dict)) else f"<{type(v).__name__} {len(v)}>") for k, v in d.items()})
    else: print(d)
