"""EML2 pipeline manager: Earth -> sso_polar parking -> eml2_halo (low_energy) -> deploy+bind."""
import json
import os
import tempfile
import time
import uuid
import zlib
from http.client import HTTPException

import sr

HERE = os.path.dirname(os.path.abspath(__file__))
# The request may or may not have arrived, so only the same key is safe to resend.
NETWORK_ERRORS = (OSError, HTTPException, EOFError, zlib.error,
                  json.JSONDecodeError, UnicodeDecodeError)
REJECTED = (400, 413, 422)  # The server refused the whole batch.
def cfg():
    with open(os.path.join(HERE, "m2_cfg.json")) as config:
        return json.load(config)
def log(*a):
    with open(os.path.join(HERE, "m2.log"), "a") as f: f.write(" ".join(str(x) for x in a) + "\n")
def halt(message):
    """Record why the manager stops, because stderr may not be kept."""
    log("HALT", message)
    raise RuntimeError(message)
def backoff(attempts):
    return min(60, 2.6 * 2 ** min(max(attempts, 1) - 1, 5))
SP = os.path.join(HERE, "m2_state.json")
def load():
    if not os.path.exists(SP):
        return {"n": 1, "bound": [], "last_launch": 0}
    try:
        with open(SP) as state:
            data = json.load(state)
        if (not isinstance(data, dict) or type(data.get("n")) is not int
                or type(data.get("last_launch")) is not int
                or not isinstance(data.get("bound"), list)):
            raise ValueError("invalid mission fields")
        return data
    except ValueError as error:
        log("HALT", repr(error))
        raise ValueError(f"Invalid {SP}. Restore verified state before restarting.") from error


def save(state):
    """Replace the checkpoint only after the complete new file is on disk."""
    with tempfile.NamedTemporaryFile(dir=HERE, mode="w", delete=False) as tmp:
        try:
            json.dump(state, tmp)
            tmp.flush()
            os.fsync(tmp.fileno())
        except BaseException:
            os.unlink(tmp.name)
            raise
    try:
        os.replace(tmp.name, SP)
    finally:
        if os.path.exists(tmp.name):
            os.unlink(tmp.name)


def batches(groups):
    """Never split a build sequence or a deploy/bind pair across requests."""
    batch = []
    for group in groups:
        if len(batch) + len(group) > 60:
            yield batch
            batch = []
        batch.extend(group)
    if batch:
        yield batch


def dispatch(state):
    """Send the persisted request and return the delay before the next step.

    Transient failures keep the request, so it is resent with the same key.
    Acceptance is not a flight receipt.
    """
    request = state["pending"]
    actions = request["actions"]
    tick = request["tick"]
    request["attempts"] = request.get("attempts", 0) + 1
    save(state)
    try:
        status, body = sr.act(actions, key=request["key"])
    except NETWORK_ERRORS as error:
        log("RETRY", tick, request["key"], repr(error))
        return backoff(request["attempts"])
    log("ACT", tick, status, [a["kind"] for a in actions])
    if status in (408, 429) or status >= 500:
        return backoff(request["attempts"])
    if status in REJECTED:
        log("REJECTED", tick, request["key"], status, json.dumps(body), json.dumps(actions))
        del state["pending"]
        save(state)
        return 60
    if status == 200:
        if not isinstance(body, dict) or body.get("ok") is False:
            halt(f"Unconfirmed request {request['key']}. Reconcile {SP}")
        count = body.get("queued")
        if not (body.get("deduplicated") is True and body.get("ok") is True
                or type(count) is int and count == len(actions)):
            halt(f"Ambiguous acceptance for {request['key']}. Reconcile {SP}")
    else:
        halt(f"HTTP {status} for {request['key']}. Reconcile {SP}")
    for action in actions:
        if action["kind"] == "bind_site_autonomy" and action.get("program_id") == "hub_ctl":
            aid = action["assembly_id"]
            if aid not in state["bound"]:
                state["bound"].append(aid)
        if action["kind"] == "build_assembly" and action["label"].startswith("R"):
            state["n"] += 1
            state["last_launch"] = tick
    del state["pending"]
    save(state)
    return 0


last_t = 0
while True:
    try:
        c = cfg()
    except (OSError, ValueError) as error:  # It may be mid-edit.
        log("CONFIG", repr(error))
        time.sleep(3)
        continue
    if c.get("pause"):
        time.sleep(3)
        continue
    st = load()
    if st.get("pending"):
        time.sleep(dispatch(st) or 2.6)
        continue
    try:
        s, w = sr.get("/v1/company/whoami")
    except NETWORK_ERRORS as error:
        log("RETRY", repr(error))
        time.sleep(3)
        continue
    if s != 200: time.sleep(2); continue
    tick, cash = w["tick"], w["cash_usd"]
    groups = []
    if tick - last_t >= 2:
        last_t = tick
        try:
            s2, t = sr.get("/v1/company/telemetry?compact=1")
        except NETWORK_ERRORS as error:
            log("RETRY", repr(error))
            time.sleep(3)
            continue
        if s2 == 200:
            kits = t.get("payload_kits", {})
            for kid, k in kits.items():
                if k.get("node_id") == c["dest"]:
                    lab = k.get("label") or kid
                    groups.append([{"kind": "deploy_kit", "kit_id": kid, "label": lab},
                             {"kind": "bind_site_autonomy", "assembly_id": lab, "program_id": c["ctl"]}])
            for aid, a in t.get("assemblies", {}).items():
                lab = a.get("label", "")
                if not lab.startswith("R") or a.get("in_transit"): continue
                if a.get("node_id") == c["park"]:
                    kl = "k" + lab[1:]
                    # Explicit telemetry overrides the local acknowledgement cache.
                    bound = aid in st["bound"]
                    if "site_autonomy_program_id" in a:
                        bound = bool(a["site_autonomy_program_id"])
                    transfer = []
                    if not bound:
                        transfer.append({"kind": "bind_site_autonomy", "assembly_id": aid, "program_id": "hub_ctl"})
                    ks = [kid for kid, k in kits.items() if k.get("label") == kl and k.get("node_id") == c["park"]]
                    if ks:
                        transfer.append({"kind": "launch_transit", "assembly_id": aid,
                                         "destination_node": c["dest"], "kits": ks,
                                         "transfer_mode": "low_energy"})
                    if transfer:
                        groups.append(transfer)
                elif str(a.get("node_id", "")).startswith("earth_") and w["home_spaceport"]["weather"]["clearance"] != "scrub" and tick - st["last_launch"] >= 2:
                    kl = "k" + lab[1:]
                    ks = [kid for kid, k in kits.items() if k.get("label") == kl and str(k.get("node_id", "")).startswith("earth_")]
                    if ks:
                        groups.append([{"kind": "launch_transit", "assembly_id": aid, "destination_node": c["park"], "launch_azimuth_deg": c["az"], "kits": ks}])
                elif a.get("node_id") == c["dest"] and c.get("scrap_stage", True):
                    groups.append([{"kind": "scrap_assembly", "assembly_id": aid}])
            sc = t.get("score", {})
            if tick % 8 < 2: log("T", tick, "cash", round(cash), "nev", round(sc.get("net_economic_value", 0)), "comp", round(sc.get("orbital_compute_revenue_usd", 0)), "asm", len(t.get("assemblies", {})), "transits", len(t.get("transits", [])))
    wx = w["home_spaceport"]["weather"]["clearance"]
    if tick < c["stop_tick"] and wx != "scrub" and cash >= c["unit_cost"] + c.get("reserve", 30000) and tick - st["last_launch"] >= c.get("min_gap", 2):
        n = st["n"]; R, K = f"R{n}", f"k{n}"
        f = c["fuel"]
        groups.append([
            {"kind": "build_assembly", "blueprint_id": c["rocket_bp"], "node_id": "earth", "label": R},
            {"kind": "build_assembly", "blueprint_id": c["sat_bp"], "node_id": "earth", "packed": True, "label": K},
            {"kind": "spot_trade", "node_id": "earth", "commodity": "lox", "delta_tonnes": 350.0},
            {"kind": "spot_trade", "node_id": "earth", "commodity": "lox", "delta_tonnes": round(f["lox"] - 350.0 + 0.2, 2)},
            {"kind": "spot_trade", "node_id": "earth", "commodity": "lch4", "delta_tonnes": round(f["lch4"] + 0.05, 2)},
            {"kind": "spot_trade", "node_id": "earth", "commodity": "lh2", "delta_tonnes": round(f["lh2"] + 0.03, 2)},
            {"kind": "bind_flight_software", "assembly_id": R, "phase": "ascent", "program_id": "ascent1"},
            {"kind": "refuel_assembly", "assembly_id": R, "lox_tonnes": f["lox"], "lch4_tonnes": f["lch4"], "lh2_tonnes": f["lh2"]},
            {"kind": "launch_transit", "assembly_id": R, "destination_node": c["park"], "launch_azimuth_deg": c["az"], "kits": [K]},
        ])
    delay = 0
    for batch in batches(groups):
        st["pending"] = {"key": uuid.uuid4().hex, "actions": batch, "tick": tick}
        delay = dispatch(st)
        if delay:
            break
    time.sleep(delay or 2.6)
