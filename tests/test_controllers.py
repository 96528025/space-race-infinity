"""Exercise the actual VM programs with the simulator's math helpers supplied locally."""
import math
import runpy
import unittest
from pathlib import Path

GNC = Path(__file__).resolve().parents[1] / "gnc"


def clamp(value, low, high):
    return max(low, min(value, high))


vm = dict(clamp=clamp, degrees=math.degrees, atan2=math.atan2, asin=math.asin)
fly = runpy.run_path(str(GNC / "ascent.py"), init_globals=vm)["step"]
operate = runpy.run_path(str(GNC / "csat8.py"), init_globals=vm)["step_site"]


def satellite(**changes):
    data = dict(bus_temp_k=320, battery_cap_kwh=130, battery_kwh=120,
                last_power_ratio=1, health=1, loop_a_kpa=260, loop_b_kpa=260,
                in_conjunction=False, collision_risk_pct=0, edac_seu_count=0,
                sel_latched=False, solar_dust_coat=0, flare_active=False)
    return {**data, **changes}


class SatelliteTests(unittest.TestCase):
    def test_hot_bus_and_gradual_recovery(self):
        memory = {}
        for temp, expected in [(356, .15), (330, .15), (328, .18), (328, .21)]:
            with self.subTest(temp=temp, expected=expected):
                out = operate(satellite(bus_temp_k=temp), memory)
                self.assertAlmostEqual(out["duty_cycle"], expected)

    def test_separate_satellites_have_independent_memory(self):
        hot, cool = {}, {}
        operate(satellite(bus_temp_k=360), hot)
        self.assertAlmostEqual(operate(satellite(), cool)["duty_cycle"], .79)
        self.assertEqual(hot["tm"], .15)

    def test_flare_scrubs_memory_without_an_existing_error(self):
        self.assertTrue(operate(satellite(flare_active=True, edac_seu_count=0), {}).get("edac_scrub", False))
        self.assertFalse(operate(satellite(), {}).get("edac_scrub", False))

    def test_low_power_limits_load(self):
        out = operate(satellite(last_power_ratio=.9), {})
        self.assertAlmostEqual(out["duty_cycle"], .70)

    def test_low_health_and_battery_request_repair(self):
        out = operate(satellite(health=.85, battery_kwh=39), {})
        self.assertEqual(out["duty_cycle"], .1)
        self.assertEqual(out["repair_kw"], 12)

    def test_collision_threshold_and_conjunction(self):
        for risk, close, evade in [(20, False, False), (20.1, False, True), (0, True, True)]:
            with self.subTest(risk=risk, close=close):
                out = operate(satellite(collision_risk_pct=risk, in_conjunction=close), {})
                self.assertEqual(out.get("evade_conjunction", False), evade)

    def test_switch_away_from_low_pressure_loop(self):
        for a, b, expected in [(220, 260, 2), (260, 220, 1), (260, 260, 3)]:
            with self.subTest(a=a, b=b):
                out = operate(satellite(loop_a_kpa=a, loop_b_kpa=b), {})
                self.assertEqual(out["coolant_loop"], expected)


class FlightTests(unittest.TestCase):
    def setUp(self):
        self.data = dict(alt_m=2000, v_radial_ms=120, v_tangential_ms=50,
                         r_m=6373000, stage_idx=0, stage_fuel_t=90,
                         dyn_pressure_pa=0, v_rel_tangential_ms=50,
                         v_air_ms=130, max_q_limit_pa=100000)

    def test_throttle_threshold(self):
        for pressure, throttle in [(82000, 1), (82001, .6)]:
            with self.subTest(pressure=pressure):
                self.data["dyn_pressure_pa"] = pressure
                self.assertEqual(fly(self.data, {})["throttle"], throttle)

    def test_first_stage_separation(self):
        self.data.update(stage_fuel_t=.3)
        result = fly(self.data, {"p": 39})
        self.assertTrue(result["stage_sep"])
        self.assertEqual(result["throttle"], 0)
        self.assertEqual(result["pitch_deg"], 39)

    def test_second_stage_cutoff(self):
        self.data.update(stage_idx=1, alt_m=180000, apoapsis_m=195000,
                         fairing_attached=True, max_thrust_kn=1000, mass_t=80)
        for peri, fuel, expected in [(151999, 1, 1), (152000, 1, 0), (140000, .05, 0)]:
            with self.subTest(peri=peri, fuel=fuel):
                self.data.update(periapsis_m=peri, stage_fuel_t=fuel)
                result = fly(self.data, {"s0": 0})
                self.assertEqual(result["throttle"], expected)
                self.assertTrue(result["fairing_jettison"])
