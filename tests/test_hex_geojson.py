import unittest

from pyproj import Transformer

from scripts.build.hex_geojson import (
    build_hex_collection,
    validate_hex_collection,
)
from scripts.build.world import COVER_TABLE, WATER_TABLE, WORLD_SOURCES


def make_world():
    transformer = Transformer.from_crs("EPSG:4326", "EPSG:3035", always_xy=True)
    easting, northing = transformer.transform(12.5, 42.5)
    return {
        "version": 1,
        "crs": "EPSG:3035",
        "units": "km",
        "origin_m": {"easting": easting, "northing": northing},
        "extent_km": {"width": 20.0, "height": 10.0, "margin": 0.0},
        "grid": {
            "layout": "odd-r-pointy-top",
            "radius_km": 5.0,
            "cols": 2,
            "rows": 1,
        },
        "sources": WORLD_SOURCES,
        "regions": [
            {"code": f"{code:02d}", "name": f"Regione {code}"}
            for code in range(1, 21)
        ],
        "owner_region": [0, -1],
        "land_area_km2": [1.0, 0.0],
        "water": [0, 1],
        "elevation_m": [100, None],
        "cover": [10, 0],
        "tables": {"water": WATER_TABLE, "cover": COVER_TABLE},
    }


class HexGeoJsonTests(unittest.TestCase):
    def test_collection_contains_only_italian_cells_with_closed_wgs84_hexagons(self):
        world = make_world()
        collection = build_hex_collection(world, "a" * 64)

        self.assertEqual(len(collection["features"]), 1)
        feature = collection["features"][0]
        self.assertEqual(feature["id"], 0)
        self.assertEqual(feature["properties"]["cell_index"], 0)
        ring = feature["geometry"]["coordinates"][0]
        self.assertEqual(len(ring), 7)
        self.assertEqual(ring[0], ring[-1])
        self.assertTrue(
            all(-180 <= lon <= 180 and -90 <= lat <= 90 for lon, lat in ring)
        )
        validate_hex_collection(collection, world, "a" * 64)

    def test_collection_rejects_stale_world_hash(self):
        world = make_world()
        collection = build_hex_collection(world, "a" * 64)

        with self.assertRaisesRegex(ValueError, "hash non valido"):
            validate_hex_collection(collection, world, "b" * 64)

    def test_collection_rejects_non_polygon_geometry(self):
        world = make_world()
        collection = build_hex_collection(world, "a" * 64)
        collection["features"][0]["geometry"]["type"] = "Point"

        with self.assertRaisesRegex(ValueError, "geometria non valida"):
            validate_hex_collection(collection, world, "a" * 64)


if __name__ == "__main__":
    unittest.main()
