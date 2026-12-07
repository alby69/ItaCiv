import unittest

from scripts.build.world import COVER_TABLE, _grid_for_bounds, validate_world


def make_world():
    return {
        "version": 1,
        "crs": "EPSG:3035",
        "units": "km",
        "origin_m": {"easting": 1000.0, "northing": 2000.0},
        "extent_km": {"width": 10.0, "height": 10.0, "margin": 1.0},
        "grid": {
            "layout": "odd-r-pointy-top",
            "radius_km": 5.0,
            "cols": 1,
            "rows": 1,
        },
        "sources": [
            "istat_municipal_boundaries_2026",
            "natural_earth_land_10m",
            "copernicus_dem_glo90",
            "esa_worldcover_2021_v200",
        ],
        "regions": [
            {"code": f"{code:02d}", "name": f"Regione {code}"}
            for code in range(1, 21)
        ],
        "owner_region": [0],
        "land_area_km2": [1.25],
        "water": [0],
        "elevation_m": [None],
        "cover": [0],
        "tables": {
            "water": [{"id": 0, "name": "terra"}, {"id": 1, "name": "acqua"}],
            "cover": COVER_TABLE,
        },
    }


class WorldTests(unittest.TestCase):
    def test_grid_extent_covers_requested_bounds_with_margin(self):
        bounds = (4_000_000.0, 1_000_000.0, 5_000_000.0, 2_000_000.0)
        grid, origin_easting, origin_northing, extent = _grid_for_bounds(
            bounds,
            radius_km=5.0,
            margin_km=30.0,
        )

        self.assertGreater(grid.cols, 1)
        self.assertGreater(grid.rows, 1)
        self.assertGreater(origin_easting, bounds[0] - 30_000)
        self.assertLess(origin_northing, bounds[3] + 30_000)
        self.assertEqual(extent["margin"], 30.0)

    def test_valid_world_obeys_array_and_region_contract(self):
        validate_world(make_world())

    def test_world_accepts_esa_worldcover_class_code(self):
        world = make_world()
        world["cover"] = [10]

        validate_world(world)

    def test_world_rejects_mismatched_array_lengths(self):
        world = make_world()
        world["cover"] = []

        with self.assertRaisesRegex(ValueError, "lunghezza"):
            validate_world(world)

    def test_world_rejects_area_without_italian_region(self):
        world = make_world()
        world["owner_region"] = [-2]

        with self.assertRaisesRegex(ValueError, "senza regione"):
            validate_world(world)

    def test_world_rejects_negative_land_area(self):
        world = make_world()
        world["land_area_km2"] = [-0.1]

        with self.assertRaisesRegex(ValueError, "area non valida"):
            validate_world(world)


if __name__ == "__main__":
    unittest.main()
