def step_site(telem, mem):
    t = telem["bus_temp_k"]
    d = mem.get("d", 1.0)
    cap = max(telem["battery_cap_kwh"], 1.0)
    b = telem["battery_kwh"] / cap
    tm = mem.get("tm", 1.0)
    if t > 336.0:
        tm -= 0.06
    elif t > 332.5:
        tm -= 0.02
    elif t < 329.0:
        tm += 0.03
    if t > 343.0:
        tm = min(tm, 0.45)
    if t > 355.0:
        tm = 0.15
    tm = clamp(tm, 0.1, 1.0)
    mem["tm"] = tm
    adj = mem.get("a", 0.0)
    if telem["last_power_ratio"] < 0.985:
        adj -= 0.03
    elif b > 0.3:
        adj += 0.02
    else:
        adj += 0.005
    adj = clamp(adj, -0.2, 0.25)
    mem["a"] = adj
    p = telem["solar_gen_kw"] / max(telem["full_duty_draw_kw"], 1.0)
    if p < 0.3:
        p = 0.75
    d = clamp(min(p + adj, tm), 0.1, 1.0)
    if telem["health"] < 0.94 and telem["battery_kwh"] < 25.0:
        d = max(0.1, d - 0.3)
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
