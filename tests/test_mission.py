"""Run one iteration of the unmodified manager against a local fake company."""
import json
import runpy
import shutil
import sys
import tempfile
import unittest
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

    def tick(self, tick=20, cash=0, weather="clear", **telemetry):
        (self.work / "m2_cfg.json").write_text(json.dumps(self.cfg))
        company = {"tick": tick, "cash_usd": cash,
                   "home_spaceport": {"weather": {"clearance": weather}}}
        responses = {"/v1/company/whoami": company,
                     "/v1/company/telemetry?compact=1": telemetry}
        api = Mock(spec=["get", "act"])
        api.get.side_effect = lambda path: (200, responses[path])
        api.act.return_value = (200, {"queued": True})
        with patch.dict(sys.modules, {"sr": api}), patch("time.sleep", side_effect=EndOfTick):
            with self.assertRaises(EndOfTick):
                runpy.run_path(str(self.work / "m2.py"))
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
