def step_site(telem, mem):
    out = {"enabled": True, "duty_cycle": 0.02, "coolant_loop": 3, "auto_repair": True, "priority": 5}
    la = telem["loop_a_kpa"]
    lb = telem["loop_b_kpa"]
    if la < 235.0 and lb >= la:
        out["coolant_loop"] = 2
    elif lb < 235.0 and la > lb:
        out["coolant_loop"] = 1
    if telem["in_conjunction"] or telem["collision_risk_pct"] > 20.0:
        out["evade_conjunction"] = True
    if telem["sel_latched"]:
        out["avionics_power_cycle"] = True
    if telem["edac_seu_count"] > 0:
        out["edac_scrub"] = True
    if telem["bus_temp_k"] < 245.0:
        out["heater_kw"] = 6.0
    return out
