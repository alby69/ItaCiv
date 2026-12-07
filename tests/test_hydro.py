import unittest

from shapely.geometry import LineString, Polygon, shape

from scripts.build.hydro import (
    HYDRO_SOURCE_IDS,
    build_hydro_collection,
    validate_hydro_collection,
)
from scripts.sources.natural_earth import NATURAL_EARTH_LAKES, NATURAL_EARTH_RIVERS


class HydroTests(unittest.TestCase):
    def setUp(self):
        self.hexes_hash = "a" * 64
        self.bounds = (0.0, 0.0, 10.0, 10.0)
        self.records = [
            (
                NATURAL_EARTH_LAKES.id,
                "lake",
                [
                    (
                        {"name": "Lago", "featurecla": "Lake", "scalerank": 2},
                        Polygon(
                            [
                                (8.0, 2.0),
                                (12.0, 2.0),
                                (12.0, 6.0),
                                (8.0, 6.0),
                            ]
                        ),
                    )
                ],
            ),
            (
                NATURAL_EARTH_RIVERS.id,
                "river",
                [
                    (
                        {"name": "Fiume", "featurecla": "River", "scalerank": 3},
                        LineString([(-2.0, 5.0), (12.0, 5.0)]),
                    )
                ],
            ),
        ]

    def test_collection_clips_and_validates_lakes_and_rivers(self):
        collection = build_hydro_collection(
            self.bounds,
            self.records,
            self.hexes_hash,
        )

        validate_hydro_collection(collection, self.hexes_hash)
        self.assertEqual(len(collection["features"]), 2)
        self.assertEqual(collection["features"][0]["properties"]["name"], "Lago")
        for feature in collection["features"]:
            min_x, min_y, max_x, max_y = shape(feature["geometry"]).bounds
            self.assertGreaterEqual(min_x, 0)
            self.assertGreaterEqual(min_y, 0)
            self.assertLessEqual(max_x, 10)
            self.assertLessEqual(max_y, 10)

    def test_duplicate_geometry_from_supplement_is_not_repeated(self):
        lake_geometry = self.records[0][2][0][1]
        self.records.append(
            (
                HYDRO_SOURCE_IDS[1],
                "lake",
                [({"name": "Duplicate"}, lake_geometry)],
            )
        )

        collection = build_hydro_collection(
            self.bounds,
            self.records,
            self.hexes_hash,
        )

        self.assertEqual(len(collection["features"]), 2)

    def test_collection_rejects_missing_water_type_and_stale_hash(self):
        with self.assertRaisesRegex(ValueError, "dati idrografici vuoti"):
            build_hydro_collection(
                self.bounds,
                self.records[:1],
                self.hexes_hash,
            )

        collection = build_hydro_collection(
            self.bounds,
            self.records,
            self.hexes_hash,
        )
        with self.assertRaisesRegex(ValueError, "struttura, fonti o hash"):
            validate_hydro_collection(collection, "b" * 64)

    def test_collection_rejects_unknown_source(self):
        self.records[0] = ("unknown_source", "lake", self.records[0][2])
        with self.assertRaisesRegex(ValueError, "fonte o tipo"):
            build_hydro_collection(
                self.bounds,
                self.records,
                self.hexes_hash,
            )

    def test_validator_rejects_geometries_outside_declared_clip(self):
        collection = build_hydro_collection(
            self.bounds,
            self.records,
            self.hexes_hash,
        )
        collection["clip_bounds"] = [1.0, 1.0, 9.0, 9.0]

        with self.assertRaisesRegex(ValueError, "geometria non valida"):
            validate_hydro_collection(collection, self.hexes_hash)


if __name__ == "__main__":
    unittest.main()
