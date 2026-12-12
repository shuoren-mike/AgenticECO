from __future__ import annotations

import argparse
import hashlib
import json
import os
from pathlib import Path
import tempfile
import unittest

import numpy as np
from PIL import Image

from adapters.taiwei.vision import (
    local_pixel_vision,
    make_deranged_control,
    run_snapshot_bundle,
    taiwei_vision,
)
from agenticeco.ledger import EvidenceLedger
from agenticeco.orchestrator import EpisodeOrchestrator
from agenticeco.providers import ExternalResultFileSpecialists
from agenticeco.schema import EpisodeConfig, SchemaError
from agenticeco.spatial_mapper import map_spatial_risk
from agenticeco.visual_schema import parse_visual_specialist_result


HERE = Path(__file__).resolve().parents[1] / "agenticeco"
SHA_A = "a" * 64


def digest(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


class VisualRuntimeTest(unittest.TestCase):
    def visual_result(self, observations):
        return {
            "schema": "agenticeco.visual_specialist_result/v1",
            "generated_utc": "2026-07-13T00:00:00Z",
            "task_id": "visual",
            "role": "visual_physical_risk",
            "observation_artifacts": observations,
            "visual_assessment": {
                "usable": True,
                "tier": "unknown",
                "bbox_norm": [0.0, 0.0, 0.2, 0.2],
                "repair_side": "unknown",
                "confidence": 1.0,
                "evidence_codes": ["routing_geometry_density"],
            },
            "provider_provenance": {
                "provider": "AgenticECO local pixel analyzer",
                "execution_mode": "local deterministic pixel analyzer",
                "task_path": "local://pixel_vision",
                "engine": "fixture_pixel_v1",
                "configuration_sha256": "b" * 64,
                "source_sha256": "c" * 64,
                "method": "test fixture",
                "data_export": False,
                "authorization": "not required; local fixture",
            },
        }

    def make_visual_config(self, root: Path, *, result_observation_override=None):
        image = root / "route.png"
        image.write_bytes(b"bounded screenshot fixture")
        geometry = root / "render_geometry.tsv"
        geometry.write_text(
            "x0_um\ty0_um\tx1_um\ty1_um\timage_origin\tx_norm\ty_norm\n"
            "0.0\t0.0\t10.0\t10.0\ttop_left\t(x-x0)/(x1-x0)\t1-(y-y0)/(y1-y0)\n"
        )
        observations = [
            {"artifact_id": "route", "sha256": digest(image)},
            {"artifact_id": "geometry", "sha256": digest(geometry)},
        ]
        result = self.visual_result(result_observation_override or observations)
        result_path = root / "visual_result.json"
        result_path.write_text(json.dumps(result))
        catalog = {
            "schema": "agenticeco.spatial_candidate_catalog/v1",
            "render_geometry_sha256": digest(geometry),
            "candidates": [
                {
                    "candidate_id": "alpha",
                    "tier": "upper",
                    "x_norm": 0.1,
                    "y_norm": 0.1,
                    "repair_side": "pre_hbt",
                },
                {
                    "candidate_id": "beta",
                    "tier": "bottom",
                    "x_norm": 0.9,
                    "y_norm": 0.9,
                    "repair_side": "post_hbt",
                },
            ],
        }
        catalog_path = root / "spatial_catalog.json"
        catalog_path.write_text(json.dumps(catalog))
        metric = {
            "wns_ns": 0.01,
            "tns_ns": 0.0,
            "drc_count": 0,
            "total_power_w": 0.0009,
            "lec": "pass",
            "checkpoint_sha256": "d" * 64,
            "evidence_class": "synthetic_smoke",
        }
        raw = {
            "schema_version": "agenticeco.episode/v1",
            "episode_id": "visual_mapper_fixture",
            "design": "gcd_fixture",
            "objective": "prove raw vision is mapped locally",
            "max_rounds": 1,
            "budgets": {"max_eda_runs": 1, "max_parallel_specialists": 1},
            "reproducibility": {
                "input_checkpoint_sha256": SHA_A,
                "tool_revisions": {"runtime": "test"},
            },
            "gates": {
                "min_wns_ns": 0.0,
                "max_drc_count": 0,
                "require_lec": True,
                "require_power_improvement": True,
            },
            "specialist_provider": {
                "kind": "external_result_files",
                "results": {
                    "visual": {
                        "path": str(result_path),
                        "sha256": digest(result_path),
                        "attestation": {
                            "provider": "AgenticECO local pixel analyzer",
                            "execution_mode": "local deterministic pixel analyzer",
                            "task_path": "local://pixel_vision",
                        },
                    }
                },
            },
            "specialist_tasks": [{
                "task_id": "visual",
                "role": "visual_physical_risk",
                "question": "Locate a spatial concern without seeing candidates.",
            }],
            "observation_artifacts": [
                {
                    "artifact_id": "route",
                    "path": str(image),
                    "sha256": digest(image),
                    "media_type": "image/png",
                    "source_checkpoint_sha256": SHA_A,
                    "allowed_task_ids": ["visual"],
                },
                {
                    "artifact_id": "geometry",
                    "path": str(geometry),
                    "sha256": digest(geometry),
                    "media_type": "text/tab-separated-values",
                    "source_checkpoint_sha256": SHA_A,
                    "allowed_task_ids": ["visual"],
                },
            ],
            "spatial_catalog": {
                "path": str(catalog_path),
                "sha256": digest(catalog_path),
                "source_checkpoint_sha256": SHA_A,
            },
            "candidates": [
                {
                    "candidate_id": "alpha",
                    "action": {"kind": "resize", "instance": "secret_alpha"},
                    "predicted_power_delta_w": -1e-6,
                    "predicted_risk": 0.0,
                },
                {
                    "candidate_id": "beta",
                    "action": {"kind": "resize", "instance": "secret_beta"},
                    "predicted_power_delta_w": -1e-6,
                    "predicted_risk": 0.0,
                },
            ],
            "eda_provider": {
                "kind": "deterministic_smoke",
                "baseline": {
                    **metric,
                    "total_power_w": 0.001,
                    "checkpoint_sha256": SHA_A,
                },
                "outcomes": {"alpha": metric, "beta": metric},
            },
        }
        return EpisodeConfig.parse(raw), result_path

    def test_old_episode_shape_remains_compatible(self):
        config = EpisodeConfig.parse(json.loads(
            (HERE / "examples" / "smoke_episode.json").read_text()
        ))
        self.assertEqual(config.observation_artifacts, ())
        self.assertIsNone(config.spatial_catalog)
        self.assertNotIn("observation_artifacts", config.as_dict())
        self.assertNotIn("spatial_catalog", config.as_dict())

    def test_visual_raw_rejects_candidate_and_instance_fields(self):
        raw = self.visual_result([{"artifact_id": "image", "sha256": SHA_A}])
        with self.assertRaisesRegex(ValueError, "expected exactly"):
            parse_visual_specialist_result(
                {**raw, "recommended_candidate_ids": ["alpha"]},
                expected_task_id="visual",
                expected_role="visual_physical_risk",
            )
        raw["visual_assessment"]["instance"] = "invented_u0"
        with self.assertRaisesRegex(ValueError, "expected exactly"):
            parse_visual_specialist_result(
                raw,
                expected_task_id="visual",
                expected_role="visual_physical_risk",
            )

    def test_visual_provider_cannot_recommend_actions(self):
        with tempfile.TemporaryDirectory() as tmp:
            config, result_path = self.make_visual_config(Path(tmp))
            provider = ExternalResultFileSpecialists(config.specialist_provider["results"])
            report = provider.run_one(config.specialist_tasks[0], ())
            self.assertEqual(report.recommended_candidate_ids, ())
            self.assertEqual(report.ranking_signal["kind"], "visual_bbox_v1")
            self.assertNotIn("candidate", result_path.read_text())

    def test_hash_bound_mapper_changes_ranking_and_records_causality(self):
        with tempfile.TemporaryDirectory() as tmp:
            config, _ = self.make_visual_config(Path(tmp))
            output = Path(tmp) / "episodes"
            result = EpisodeOrchestrator(config, output).run()
            self.assertEqual(result["accepted_candidate_id"], "beta")
            root = output / config.episode_id
            task = json.loads((root / "tasks/visual/task.json").read_text())
            self.assertFalse(task["candidate_contract_disclosed"])
            self.assertFalse(task["spatial_catalog_disclosed"])
            self.assertNotIn("plans/candidate_allow_list.json", task["allowed_inputs"])
            mapper_input = (root / "algorithms/spatial_mapper_v1/input.json").read_text()
            self.assertNotIn("secret_alpha", mapper_input)
            attempt = result["attempts"][0]["ranking_causality"]
            self.assertEqual(attempt["candidate_id"], "beta")
            self.assertGreater(
                attempt["score_components"]["deterministic_spatial_mapper_vote"], 0
            )
            self.assertTrue(attempt["visual_causal_sources"])
            EvidenceLedger(root, create=False).verify()

    def test_observation_and_geometry_bindings_fail_closed(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            config, _ = self.make_visual_config(root)
            raw = config.as_dict()
            raw["episode_id"] = "bad_image_hash"
            raw["observation_artifacts"][0]["sha256"] = "f" * 64
            with self.assertRaisesRegex(RuntimeError, "SHA-256 mismatch"):
                EpisodeOrchestrator(EpisodeConfig.parse(raw), root / "out1").run()

        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            bogus = [{"artifact_id": "route", "sha256": "e" * 64}]
            config, _ = self.make_visual_config(root, result_observation_override=bogus)
            with self.assertRaisesRegex(RuntimeError, "observation binding mismatch"):
                EpisodeOrchestrator(config, root / "out2").run()

    def test_image_observation_requires_spatial_catalog(self):
        raw = json.loads((HERE / "examples" / "smoke_episode.json").read_text())
        raw["observation_artifacts"] = [{
            "artifact_id": "image",
            "path": "/tmp/image.png",
            "sha256": SHA_A,
            "media_type": "image/png",
            "source_checkpoint_sha256": SHA_A,
            "allowed_task_ids": ["sta"],
        }]
        with self.assertRaisesRegex(SchemaError, "spatial_catalog is required"):
            EpisodeConfig.parse(raw)


class LocalPixelVisionTest(unittest.TestCase):
    def test_hotspot_and_whitespace_are_local_candidate_blind(self):
        placement = np.zeros((100, 100, 3), dtype=np.uint8)
        routing = np.zeros_like(placement)
        placement[15:45, 65:95] = 180
        routing[15:45, 65:95] = 255
        hot, diagnostic = local_pixel_vision.analyze_pixels(
            placement,
            routing,
            mode="hotspot",
            window_fraction=0.2,
            nonblack_threshold=8,
        )
        self.assertTrue(hot["usable"])
        self.assertGreater(hot["bbox_norm"][0], 0.5)
        self.assertLess(hot["bbox_norm"][1], 0.5)
        self.assertEqual(hot["tier"], "unknown")
        self.assertNotIn("candidate", json.dumps(hot))
        self.assertEqual(diagnostic["mode"], "hotspot")

        placement[:] = 200
        routing[:] = 200
        placement[60:90, 10:40] = 0
        routing[60:90, 10:40] = 0
        empty, _ = local_pixel_vision.analyze_pixels(
            placement,
            routing,
            mode="whitespace",
            window_fraction=0.2,
            nonblack_threshold=8,
        )
        self.assertTrue(empty["usable"])
        self.assertLess(empty["bbox_norm"][0], 0.5)
        self.assertGreater(empty["bbox_norm"][1], 0.5)
        self.assertEqual(empty["evidence_codes"], ["whitespace"])

    def test_create_new_refuses_overwrite(self):
        with tempfile.TemporaryDirectory() as tmp:
            path = Path(tmp) / "result.json"
            local_pixel_vision.write_new(path, b"one")
            with self.assertRaises(FileExistsError):
                local_pixel_vision.write_new(path, b"two")

    def test_aligned_vs_deranged_bbox_flips_deterministic_mapping(self):
        geometry_sha = "9" * 64
        catalog = {
            "schema": "agenticeco.spatial_candidate_catalog/v1",
            "render_geometry_sha256": geometry_sha,
            "candidates": [
                {"candidate_id": "left", "tier": "upper", "x_norm": 0.1,
                 "y_norm": 0.1, "repair_side": "pre_hbt"},
                {"candidate_id": "right", "tier": "upper", "x_norm": 0.9,
                 "y_norm": 0.9, "repair_side": "pre_hbt"},
            ],
        }
        common = {
            "kind": "visual_bbox_v1",
            "task_id": "visual",
            "observation_artifacts": [{"artifact_id": "geometry", "sha256": geometry_sha}],
            "tier": "unknown",
            "repair_side": "unknown",
            "confidence": 1.0,
            "usable": True,
            "evidence_codes": ["whitespace"],
        }
        aligned = map_spatial_risk(catalog, [{**common, "bbox_norm": [0, 0, 0.2, 0.2]}])
        deranged = map_spatial_risk(catalog, [{**common, "bbox_norm": [0.8, 0.8, 1, 1]}])
        self.assertEqual(aligned["recommended_candidate_ids"], ["left"])
        self.assertEqual(deranged["recommended_candidate_ids"], ["right"])

    def test_horizontal_derangement_preserves_y_and_flips_x(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            source = root / "source.png"
            destination = root / "flipped.png"
            pixels = np.zeros((2, 4, 3), dtype=np.uint8)
            pixels[0, 0] = 255
            Image.fromarray(pixels).save(source)
            self.assertEqual(
                make_deranged_control.transform_image(
                    source, destination, "flip_horizontal"
                ),
                (4, 2),
            )
            flipped = np.asarray(Image.open(destination).convert("RGB"))
            self.assertTrue((flipped[0, 3] == 255).all())
            self.assertEqual(int(flipped[1].max()), 0)

    def test_external_codex_prompt_is_candidate_blind_and_requires_authorization(self):
        prompt = taiwei_vision.build_prompt()
        self.assertIn("not given candidates", prompt)
        self.assertNotIn("candidate_id", prompt)
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            image = root / "image.png"
            geometry = root / "geometry.tsv"
            image.write_bytes(b"fixture")
            geometry.write_bytes(b"fixture")
            args = argparse.Namespace(
                image=str(image),
                image_sha256=digest(image),
                geometry=str(geometry),
                geometry_sha256=digest(geometry),
                pi_authorized_external_export=False,
            )
            with self.assertRaisesRegex(PermissionError, "explicit PI authorization"):
                taiwei_vision.create_result(args)


class SnapshotBundleSyntheticTest(unittest.TestCase):
    def test_runner_hashes_aligned_pngs_geometry_and_excludes_fake_libs(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp)
            fake_openroad = root / "openroad"
            fake_openroad.write_text(
                "#!/usr/bin/env python3\n"
                "import os,sys\n"
                "from pathlib import Path\n"
                "from PIL import Image\n"
                "o=Path(os.environ['A4ECO_SNAPSHOT_DIR'])\n"
                "if 'snapshot_route.tcl' in sys.argv[-1]:\n"
                " p=o/'render_geometry.tsv'; p.write_text('x0_um\\ty0_um\\tx1_um\\ty1_um\\timage_origin\\tx_norm\\ty_norm\\n0\\t0\\t1\\t1\\ttop_left\\t(x-x0)/(x1-x0)\\t1-(y-y0)/(y1-y0)\\n')\n"
                " names=['route_geometry.png','route_signal_geometry.png','placement_geometry.png']\n"
                "else:\n"
                " names=['final_geometry.png']; (o/'timing_checks.rpt').write_text('wns max 0.0\\n')\n"
                "for n in names: Image.new('RGB',(256,192),(10,20,30)).save(o/n)\n"
            )
            fake_openroad.chmod(0o755)
            inputs = {}
            for name in ("route.odb", "final.odb", "final.sdc", "final.spef"):
                path = root / name
                path.write_bytes(name.encode())
                inputs[name] = path
            upper, bottom = root / "upper", root / "bottom"
            upper.mkdir()
            bottom.mkdir()
            (upper / "upper.lib").write_text("library upper")
            (upper / "upper_FAKE.lib").write_text("library fake")
            (bottom / "bottom.lib").write_text("library bottom")
            output = root / "bundle"
            args = run_snapshot_bundle.parse_args([
                "--openroad", str(fake_openroad),
                "--route-odb", str(inputs["route.odb"]),
                "--final-odb", str(inputs["final.odb"]),
                "--sdc", str(inputs["final.sdc"]),
                "--spef", str(inputs["final.spef"]),
                "--liberty-dir", str(upper),
                "--liberty-dir", str(bottom),
                "--output-dir", str(output),
                "--width", "256",
            ])
            manifest_path = run_snapshot_bundle.create_bundle(args)
            manifest = json.loads(manifest_path.read_text())
            image_sizes = {
                (item["width_px"], item["height_px"])
                for item in manifest["artifacts"] if item["media_type"] == "image/png"
            }
            self.assertEqual(image_sizes, {(256, 192)})
            self.assertTrue(any(
                item["path"] == "render_geometry.tsv" for item in manifest["artifacts"]
            ))
            liberty = [item for item in manifest["inputs"] if item["role"].startswith("liberty_")]
            self.assertEqual(len(liberty), 2)
            self.assertFalse(any("FAKE" in item["path"] for item in liberty))
            self.assertEqual(
                manifest["availability"]["routing_congestion_heatmap_image"]["status"],
                "NA",
            )


if __name__ == "__main__":
    unittest.main()
