"""Run one iteration of the unmodified manager against a local fake company."""
import json
import runpy
import shutil
import sys
import tempfile
import unittest
import zlib
from pathlib import Path
from unittest.mock import Mock, patch

ROOT = Path(__file__).resolve().parents[1]


class EndOfTick(BaseException):
    """Bypass the manager's retry handler when it reaches its sleep."""


class MissionTests(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        self.work = Path(temp.name)
        shutil.copyfile(ROOT / "m2.py", self.work / "m2.py")
        self.cfg = json.loads((ROOT / "m2_cfg.json").read_text())
        self.cfg.update(stop_tick=100, reserve=30000, unit_cost=790000, min_gap=3)

        self.state = self.work / "m2_state.json"
        self.calls = []

    def tick(self, tick=20, cash=0, weather="clear", results=None, config=None, **telemetry):
        (self.work / "m2_cfg.json").write_text(json.dumps(self.cfg) if config is None else config)
        company = {"tick": tick, "cash_usd": cash,
                   "home_spaceport": {"weather": {"clearance": weather}}}
        responses = {"/v1/company/whoami": company,
                     "/v1/company/telemetry?compact=1": telemetry}
        api = Mock(spec=["get", "act"])
        api.get.side_effect = lambda path: (200, responses[path])
        def submit(actions, key=None):
            self.calls.append((actions, key))
            if results:
                result = results.pop(0)
                if isinstance(result, Exception):
                    raise result
                return result
            return 200, {"ok": True, "queued": len(actions)}
        api.act.side_effect = submit
        with patch.dict(sys.modules, {"sr": api}), patch("time.sleep", side_effect=EndOfTick) as sleep:
            with self.assertRaises(EndOfTick):
                runpy.run_path(str(self.work / "m2.py"))
        self.slept = sleep.call_args.args[0]
        log = self.work / "m2.log"
        if log.exists():
            self.assertNotIn("ERR ", log.read_text())
        return [call.args[0] for call in api.act.call_args_list]

    def test_exact_budget_builds_one_matching_pair(self):
        batch, = self.tick(cash=820000)
        self.assertEqual([a["kind"] for a in batch],
                         ["build_assembly"] * 2 + ["spot_trade"] * 4 +
                         ["bind_flight_software", "refuel_assembly", "launch_transit"])
        self.assertEqual(batch[0]["label"], "R1")
        self.assertEqual(batch[1]["label"], "k1")
        self.assertEqual(batch[-1]["kits"], ["k1"])
        self.assertEqual(batch[-1]["destination_node"], self.cfg["park"])

        self.assertEqual(batch[6], dict(kind="bind_flight_software", assembly_id="R1",
                                        phase="ascent", program_id="ascent1"))
        self.assertEqual([(a["commodity"], a["delta_tonnes"]) for a in batch[2:6]],
                         [("lox", 350), ("lox", 337.17), ("lch4", 143.05), ("lh2", 30.06)])
        self.assertEqual(batch[7], dict(kind="refuel_assembly", assembly_id="R1",
                                        lox_tonnes=686.97, lch4_tonnes=143, lh2_tonnes=30.03))

    def test_accepted_hub_is_not_bound_twice(self):
        fleet = self.fleet(self.cfg["park"])
        self.tick(**fleet)
        self.assertFalse(any(a["kind"] == "bind_site_autonomy"
                             for batch in self.tick(tick=24, **fleet) for a in batch))

    def test_503_does_not_commit_binding_or_new_launch(self):
        self.tick(cash=900000, results=[(503, {})], **self.fleet(self.cfg["park"]))
        state = json.loads(self.state.read_text())
        self.assertEqual((state["bound"], state["n"], state["last_launch"]), ([], 1, 0))
        self.assertTrue(self.calls[0][1])
        self.tick(tick=21)
        self.assertEqual(self.calls[0], self.calls[1])
        state = json.loads(self.state.read_text())
        self.assertEqual((state["bound"], state["n"], state["last_launch"]), (["rocket"], 2, 20))

    def test_timeout_disconnect_then_duplicate_ack(self):
        self.tick(cash=900000, results=[TimeoutError()])
        self.tick(tick=21, results=[ConnectionResetError()])
        self.assertEqual(json.loads(self.state.read_text())["n"], 1)
        self.tick(tick=22, results=[(200, {"ok": True, "deduplicated": True})])
        self.assertEqual(len(self.calls), 3)
        self.assertTrue(self.calls[0][1])
        self.assertEqual(self.calls, [self.calls[0]] * 3)
        self.assertEqual(json.loads(self.state.read_text())["n"], 2)

    def test_200_without_acceptance_is_not_success(self):
        with self.assertRaisesRegex(RuntimeError, "Unconfirmed"):
            self.tick(cash=900000, results=[(200, {"ok": False})])
        self.assertEqual(json.loads(self.state.read_text())["n"], 1)

    def test_interrupted_write_preserves_previous_file(self):
        previous = '{"n":4,"bound":[],"last_launch":1}'
        self.state.write_text(previous)
        with patch("os.replace", side_effect=OSError("disk error")):
            with self.assertRaises(OSError):
                self.tick(cash=900000)
        self.assertEqual(self.state.read_text(), previous)
        self.assertEqual(self.calls, [])

    def test_partial_acceptance_stops_for_reconciliation(self):
        with self.assertRaisesRegex(RuntimeError, "Ambiguous"):
            self.tick(cash=900000, results=[(200, {"ok": True, "queued": 1})])
        self.assertEqual(json.loads(self.state.read_text())["n"], 1)

    def test_long_outage_backs_off_then_recovers(self):
        delays = []
        for i in range(8):
            self.tick(tick=20+i, cash=900000, results=[(503, {})])
            delays.append(self.slept)
        self.assertEqual(delays, [2.6, 5.2, 10.4, 20.8, 41.6, 60, 60, 60])
        self.tick(tick=28)
        self.assertEqual(self.slept, 2.6)
        self.assertEqual(self.calls, [self.calls[0]] * 9)
        state = json.loads(self.state.read_text())
        self.assertEqual(state["n"], 2)
        self.assertNotIn("pending", state)

    def test_truncated_compressed_reply_is_retried(self):
        for error in (EOFError(), zlib.error()):
            self.tick(cash=900000, results=[error])
        self.tick(tick=21)
        self.assertEqual(self.calls, [self.calls[0]] * 3)

    def test_rejected_batch_is_logged_and_replanned(self):
        for status in (400, 413, 422):
            with self.subTest(status=status):
                self.tick(cash=900000, results=[(status, {"error": "bad_request"})])
                self.assertEqual(self.slept, 60)
                state = json.loads(self.state.read_text())
                self.assertEqual((state["n"], state["last_launch"]), (1, 0))
                self.assertNotIn("pending", state)
                self.assertIn(f"{self.calls[-1][1]} {status}", (self.work / "m2.log").read_text())
        self.tick(tick=21, cash=900000)
        self.assertEqual(self.calls[-1][0][0]["label"], "R1")
        self.assertEqual(len({key for _, key in self.calls}), 4)

    def test_unclear_refusal_halts_and_keeps_request(self):
        for status in (401, 409):
            with self.subTest(status=status):
                with self.assertRaisesRegex(RuntimeError, f"HTTP {status}"):
                    self.tick(cash=900000, results=[(status, {})])
                self.assertIn(f"HALT HTTP {status}", (self.work / "m2.log").read_text())
                self.assertEqual(json.loads(self.state.read_text())["pending"]["key"], self.calls[0][1])

    def test_config_mid_edit_waits_without_sending(self):
        self.assertEqual(self.tick(cash=900000, config='{"dest":'), [])
        self.assertIn("CONFIG", (self.work / "m2.log").read_text())
        self.assertEqual(len(self.tick(cash=900000)), 1)

    def test_crash_after_acceptance_keeps_original_request(self):
        import os
        replace = os.replace
        def fail_commit(source, target):
            if Path(target).exists():
                raise OSError("disk error")
            replace(source, target)
        with patch("os.replace", side_effect=fail_commit):
            with self.assertRaises(OSError):
                self.tick(cash=900000)
        self.assertEqual(json.loads(self.state.read_text())["n"], 1)
        self.tick(tick=21, results=[(200, {"ok": True, "deduplicated": True})])
        self.assertEqual(self.calls[0], self.calls[1])
        self.assertEqual(json.loads(self.state.read_text())["n"], 2)

    def test_telemetry_can_disprove_local_binding(self):
        fleet = self.fleet(self.cfg["park"])
        self.tick(**fleet)
        fleet["assemblies"]["rocket"]["site_autonomy_program_id"] = None
        self.assertEqual(self.tick(tick=24, **fleet)[0][0]["program_id"], "hub_ctl")

    def test_corrupt_state_stops_before_submission(self):
        self.state.write_text("")
        with self.assertRaisesRegex(ValueError, "m2_state"):
            self.tick(cash=900000)
        self.assertEqual(self.calls, [])
        self.assertEqual(self.state.read_text(), "")

    def test_partial_batch_failure_only_replays_failed_batch(self):
        kits = {str(i): dict(node_id=self.cfg["dest"]) for i in range(30)}
        self.tick(cash=900000, payload_kits=kits, results=[(200, {"queued": 60}), (503, {})])
        self.assertEqual(json.loads(self.state.read_text())["n"], 1)
        self.tick(tick=21)
        self.assertEqual(self.calls[1], self.calls[2])
        self.assertNotEqual(self.calls[0][1], self.calls[1][1])

    def test_insufficient_reserve(self):
        self.assertEqual(self.tick(cash=819999), [])

    def test_weather_scrub_blocks_new_launch_and_retry(self):
        self.assertEqual(self.tick(cash=900000, weather="scrub",
                                   **self.fleet("earth_plesetsk")), [])

    def test_stop_tick_blocks_new_build(self):
        self.assertEqual(self.tick(tick=100, cash=900000), [])

    def test_launch_spacing_survives_restart(self):
        self.tick(tick=20, cash=900000)
        self.assertEqual(self.tick(tick=22, cash=900000), [])
        self.assertEqual(self.tick(tick=23, cash=900000)[0][0]["label"], "R2")

    @staticmethod
    def fleet(node, moving=False):
        return dict(assemblies={"rocket": dict(label="R1", node_id=node, in_transit=moving)},
                    payload_kits={"payload": dict(label="k1", node_id=node)})

    def test_in_transit_stage_is_skipped(self):
        self.assertEqual(self.tick(**self.fleet(self.cfg["park"], True)), [])

    def test_transfer_carries_only_matching_kit(self):
        fleet = self.fleet(self.cfg["park"])
        fleet["payload_kits"]["other"] = dict(label="k2", node_id=self.cfg["park"])
        batch, = self.tick(**fleet)
        bind, transfer = batch
        self.assertEqual(bind["program_id"], "hub_ctl")
        self.assertEqual(transfer["kits"], ["payload"])
        self.assertEqual(transfer["transfer_mode"], "low_energy")
        self.assertEqual(transfer["destination_node"], self.cfg["dest"])

    def test_arrival_deploys_binds_then_scraps(self):
        batch, = self.tick(**self.fleet(self.cfg["dest"]))
        self.assertEqual(batch, [
            dict(kind="deploy_kit", kit_id="payload", label="k1"),
            dict(kind="bind_site_autonomy", assembly_id="k1", program_id=self.cfg["ctl"]),
            dict(kind="scrap_assembly", assembly_id="rocket"),
        ])

    def test_batch_limit_without_losing_kits(self):
        kits = {str(i): dict(node_id=self.cfg["dest"]) for i in range(31)}
        batches = self.tick(payload_kits=kits)
        self.assertEqual(list(map(len, batches)), [60, 2])
        self.assertCountEqual([a["kit_id"] for b in batches for a in b
                               if a["kind"] == "deploy_kit"], kits.keys())
