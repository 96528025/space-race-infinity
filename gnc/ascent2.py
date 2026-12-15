def step(telem, mem):
    alt = telem["alt_m"]
    vr = telem["v_radial_ms"]
    vt = telem["v_tangential_ms"]
    r = telem["r_m"]
    st = telem["stage_idx"]
    fuel = telem["stage_fuel_t"]
    q = telem["dyn_pressure_pa"]
    if mem.get("s0") == None:
        mem["s0"] = st
    if st == mem["s0"]:
        if fuel <= 0.3:
            return {"throttle": 0.0, "pitch_deg": mem.get("p", 45.0), "stage_sep": True}
        vrel = telem["v_rel_tangential_ms"]
        prog = 90.0 - 64.0 * clamp((alt - 800.0) / 60000.0, 0.0, 1.0) ** 0.55
        pitch = prog
        if q > 2500.0 and telem["v_air_ms"] > 45.0:
            fpa = degrees(atan2(vr, max(vrel, 0.1)))
            pitch = clamp(prog, fpa - 5.0, fpa + 5.0)
        thr = 1.0
        if q > 0.82 * telem["max_q_limit_pa"]:
            thr = 0.6
        mem["p"] = pitch
        return {"throttle": thr, "pitch_deg": pitch}
    mu = 3.986004418e14
    ht = 190000.0
    peri = telem["periapsis_m"]
    apo = telem["apoapsis_m"]
    out = {}
    if alt > 112000.0 and telem["fairing_attached"]:
        out["fairing_jettison"] = True
    if peri >= 152000.0:
        out["throttle"] = 0.0
        out["pitch_deg"] = 0.0
        return out
    if fuel <= 0.05:
        out["throttle"] = 0.0
        out["pitch_deg"] = 0.0
        out["stage_sep"] = True
        return out
    a = telem["max_thrust_kn"] / max(telem["mass_t"], 0.1)
    ar = 0.0004 * (ht - alt) - 0.04 * vr
    need = ar + mu / (r * r) - vt * vt / r
    s = clamp(need / max(a, 0.1), -0.35, 0.7)
    out["throttle"] = 1.0
    out["pitch_deg"] = degrees(asin(s))
    return out
