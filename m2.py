"""EML2 pipeline manager: Earth -> sso_polar parking -> eml2_halo (low_energy) -> deploy+bind."""
import json, time, os, sr
HERE = os.path.dirname(os.path.abspath(__file__))
def cfg():
    with open(os.path.join(HERE, "m2_cfg.json")) as config:
        return json.load(config)
def log(*a):
    with open(os.path.join(HERE, "m2.log"), "a") as f: f.write(" ".join(str(x) for x in a) + "\n")
SP = os.path.join(HERE, "m2_state.json")
def load():
    if not os.path.exists(SP):
        return {"n": 1, "bound": [], "last_launch": 0}
    with open(SP) as state:
        return json.load(state)
last_t = 0
while True:
    try:
        c = cfg()
        if c.get("pause"): time.sleep(3); continue
        st = load()
        s, w = sr.get("/v1/company/whoami")
        if s != 200: time.sleep(2); continue
        tick, cash = w["tick"], w["cash_usd"]
        acts = []
        if tick - last_t >= 2:
            last_t = tick
            s2, t = sr.get("/v1/company/telemetry?compact=1")
            if s2 == 200:
                kits = t.get("payload_kits", {})
                for kid, k in kits.items():
                    if k.get("node_id") == c["dest"]:
                        lab = k.get("label") or kid
                        acts += [{"kind": "deploy_kit", "kit_id": kid, "label": lab},
                                 {"kind": "bind_site_autonomy", "assembly_id": lab, "program_id": c["ctl"]}]
                for aid, a in t.get("assemblies", {}).items():
                    lab = a.get("label", "")
                    if not lab.startswith("R") or a.get("in_transit"): continue
                    if a.get("node_id") == c["park"]:
                        kl = "k" + lab[1:]
                        if aid not in st["bound"]:
                            acts.append({"kind": "bind_site_autonomy", "assembly_id": aid, "program_id": "hub_ctl"}); st["bound"].append(aid)
                        ks = [kid for kid, k in kits.items() if k.get("label") == kl and k.get("node_id") == c["park"]]
                        if ks:
                            acts.append({"kind": "launch_transit", "assembly_id": aid, "destination_node": c["dest"], "kits": ks, "transfer_mode": "low_energy"})
                    elif str(a.get("node_id", "")).startswith("earth_") and w["home_spaceport"]["weather"]["clearance"] != "scrub" and tick - st["last_launch"] >= 2:
                        kl = "k" + lab[1:]
                        ks = [kid for kid, k in kits.items() if k.get("label") == kl and str(k.get("node_id", "")).startswith("earth_")]
                        if ks:
                            acts.append({"kind": "launch_transit", "assembly_id": aid, "destination_node": c["park"], "launch_azimuth_deg": c["az"], "kits": ks})
                    elif a.get("node_id") == c["dest"] and c.get("scrap_stage", True):
                        acts.append({"kind": "scrap_assembly", "assembly_id": aid})
                sc = t.get("score", {})
                if tick % 8 < 2: log("T", tick, "cash", round(cash), "nev", round(sc.get("net_economic_value", 0)), "comp", round(sc.get("orbital_compute_revenue_usd", 0)), "asm", len(t.get("assemblies", {})), "transits", len(t.get("transits", [])))
        wx = w["home_spaceport"]["weather"]["clearance"]
        if tick < c["stop_tick"] and wx != "scrub" and cash >= c["unit_cost"] + c.get("reserve", 30000) and tick - st["last_launch"] >= c.get("min_gap", 2):
            n = st["n"]; R, K = f"R{n}", f"k{n}"
            f = c["fuel"]
            acts += [
                {"kind": "build_assembly", "blueprint_id": c["rocket_bp"], "node_id": "earth", "label": R},
                {"kind": "build_assembly", "blueprint_id": c["sat_bp"], "node_id": "earth", "packed": True, "label": K},
                {"kind": "spot_trade", "node_id": "earth", "commodity": "lox", "delta_tonnes": 350.0},
                {"kind": "spot_trade", "node_id": "earth", "commodity": "lox", "delta_tonnes": round(f["lox"] - 350.0 + 0.2, 2)},
                {"kind": "spot_trade", "node_id": "earth", "commodity": "lch4", "delta_tonnes": round(f["lch4"] + 0.05, 2)},
                {"kind": "spot_trade", "node_id": "earth", "commodity": "lh2", "delta_tonnes": round(f["lh2"] + 0.03, 2)},
                {"kind": "bind_flight_software", "assembly_id": R, "phase": "ascent", "program_id": "ascent1"},
                {"kind": "refuel_assembly", "assembly_id": R, "lox_tonnes": f["lox"], "lch4_tonnes": f["lch4"], "lh2_tonnes": f["lh2"]},
                {"kind": "launch_transit", "assembly_id": R, "destination_node": c["park"], "launch_azimuth_deg": c["az"], "kits": [K]},
            ]
            st["n"] = n + 1; st["last_launch"] = tick
        with open(SP, "w") as state:
            json.dump(st, state)
        for i in range(0, len(acts), 60):
            s3, r = sr.act(acts[i:i+60]); log("ACT", tick, s3, [a["kind"] for a in acts[i:i+60]])
        time.sleep(2.6)
    except Exception as e:
        log("ERR", repr(e)); time.sleep(3)
