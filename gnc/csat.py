def step_site(telem, mem):
    t = telem["bus_temp_k"]
    d = mem.get("d", 1.0)
    cap = max(telem["battery_cap_kwh"], 1.0)
    b = telem["battery_kwh"] / cap
    if t > 336.0:
        d -= 0.08
    elif t > 331.0:
        d -= 0.02
    elif t < 326.0:
        d += 0.03
    if b < 0.12:
        d -= 0.06
    elif b < 0.25:
        d -= 0.02
    d = clamp(d, 0.1, 1.0)
    mem["d"] = d
    la = telem["loop_a_kpa"]
    lb = telem["loop_b_kpa"]
    loop = 3
    if la < 235.0 and lb >= la:
        loop = 2
    elif lb < 235.0 and la > lb:
        loop = 1
    out = {"duty_cycle": d, "enabled": True, "coolant_loop": loop, "auto_repair": True, "priority": 5}
    if telem["health"] < 0.9:
        out["repair_kw"] = 12.0
    if telem["in_conjunction"] or telem["collision_risk_pct"] > 20.0:
        out["evade_conjunction"] = True
    if telem["edac_seu_count"] > 0:
        out["edac_scrub"] = True
    if telem["sel_latched"]:
        out["avionics_power_cycle"] = True
    if telem["solar_dust_coat"] > 0.05:
        out["eds_dust_sweep_kw"] = 5.0
    if telem["flare_active"]:
        out["edac_scrub"] = True
    if t < 240.0:
        out["heater_kw"] = 10.0
    return out
