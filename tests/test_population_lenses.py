import gzip
import json
import tempfile
import unittest
from pathlib import Path

from scripts.build.population_lenses import (
    _allocate_capped,
    _allocate_integer,
    validate_lenses,
)
from scripts.sources.istat_population_grid import (
    _validate_record,
    iter_population_grid,
    parse_grid_id,
)


def make_world():
    return {
        "grid": {
            "layout": "odd-r-pointy-top",
            "radius_km": 5.0,
            "cols": 1,
            "rows": 1,
        },
        "origin_m": {"easting": 1000.0, "northing": 2000.0},
        "owner_region": [0],
        "land_area_km2": [2.0],
    }


def make_lenses(world_sha256="hash"):
    return {
        "version": 1,
        "world_sha256": world_sha256,
        "grid": {
            "layout": "odd-r-pointy-top",
            "radius_km": 5.0,
            "cols": 1,
            "rows": 1,
            "origin_m": {"easting": 1000.0, "northing": 2000.0},
        },
        "groups": [{"id": "population", "name": "Popolazione"}],
        "build": {"population_2026": 2, "age_65_plus_2026": 1},
        "lenses": [
            {"id": "population", "values": [2]},
            {"id": "density", "values": [1.0]},
            {"id": "age_65_plus", "values": [1]},
            {"id": "percent_over_64", "values": [0.5]},
        ],
    }


class PopulationGridTests(unittest.TestCase):
    def test_grid_id_returns_easting_then_northing(self):
        self.assertEqual(
            parse_grid_id("CRS3035RES1000mN1386000E4558000"),
            (4_558_000, 1_386_000),
        )

    def test_grid_id_rejects_unexpected_format(self):
        with self.assertRaisesRegex(ValueError, "GRD_ID"):
            parse_grid_id("not-a-grid-cell")

    def test_record_accepts_age_weight_above_total_weight(self):
        record = _validate_record(
            {
                "GRD_ID": "CRS3035RES1000mN1386000E4558000",
                "TOT_P_2021": 3,
                "Y_GE65": 5,
            }
        )
        self.assertEqual(record["population_2021"], 3)
        self.assertEqual(record["age_65_plus_2021"], 5)

    def test_cached_normalized_record_is_readable(self):
        record = {
            "grid_id": "CRS3035RES1000mN1386000E4558000",
            "population_2021": 3,
            "age_65_plus_2021": 5,
        }
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "grid.jsonl.gz"
            with gzip.open(path, "wt", encoding="utf-8") as output:
                output.write(json.dumps(record) + "\n")

            self.assertEqual(list(iter_population_grid(path)), [record])


class PopulationAllocationTests(unittest.TestCase):
    def test_integer_allocation_conserves_total_with_deterministic_ties(self):
        self.assertEqual(
            _allocate_integer(5, {2: 1, 0: 1, 1: 1}),
            {2: 1, 0: 2, 1: 2},
        )

    def test_capped_allocation_respects_population_capacities(self):
        allocation = _allocate_capped(
            6,
            {0: 9, 1: 1},
            {0: 2, 1: 10},
        )
        self.assertEqual(allocation, {0: 2, 1: 4})
        self.assertEqual(sum(allocation.values()), 6)
        self.assertLessEqual(allocation[0], 2)
        self.assertLessEqual(allocation[1], 10)


class PopulationLensValidationTests(unittest.TestCase):
    def test_valid_lenses_match_world_and_population_totals(self):
        validate_lenses(make_lenses(), make_world(), "hash")

    def test_lenses_reject_world_hash_mismatch(self):
        with self.assertRaisesRegex(ValueError, "hash world.json"):
            validate_lenses(make_lenses(), make_world(), "other-hash")


if __name__ == "__main__":
    unittest.main()
