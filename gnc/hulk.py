def step_site(telem, mem):
    out = {"enabled": False, "duty_cycle": 0.0, "coolant_loop": 3, "cryocooler_kw": 0.0}
    v = {}
    if telem["fuel_lh2_t"] > 0.0:
        v["lh2"] = telem["fuel_lh2_t"]
    if telem["fuel_lox_t"] > 0.0:
        v["lox"] = telem["fuel_lox_t"]
    if telem["fuel_lch4_t"] > 0.0:
        v["lch4"] = telem["fuel_lch4_t"]
    if len(v) > 0:
        out["vent"] = v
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
    return out
