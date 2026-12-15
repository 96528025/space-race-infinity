def step_site(telem, mem):
    out = {"enabled": True, "duty_cycle": 1.0, "recipe": "fabricate_parts", "coolant_loop": 3, "auto_repair": True, "priority": 5}
    over = telem["storage_used_t"] - telem["storage_cap_t"] + 12.0
    if over > 0.0 and telem["inv_metals"] > 120.0:
        out["vent"] = {"metals": min(over, telem["inv_metals"] - 120.0)}
    la = telem["loop_a_kpa"]
    lb = telem["loop_b_kpa"]
    if la < 235.0 and lb >= la:
        out["coolant_loop"] = 2
    elif lb < 235.0 and la > lb:
        out["coolant_loop"] = 1
    if telem["in_conjunction"] or telem["collision_risk_pct"] > 20.0:
        out["evade_conjunction"] = True
    if telem["bus_temp_k"] > 340.0:
        out["duty_cycle"] = 0.3
    mem["u"] = telem["storage_used_t"]
    mem["c"] = telem["storage_cap_t"]
    return out
