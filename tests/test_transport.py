import unittest

from shapely.geometry import LineString, shape

from scripts.build.transport import (
    TRANSPORT_SOURCE_IDS,
    build_transport_collection,
    validate_transport_collection,
)
from scripts.sources.natural_earth import NATURAL_EARTH_TRANSPORT_SOURCES


class TransportTests(unittest.TestCase):
    def setUp(self):
        self.hexes_hash = "a" * 64
        self.bounds = (0.0, 0.0, 10.0, 10.0)
        self.source_files = [
            {
                "source_id": source.id,
                "file": f"data/raw/{source.filename}",
                "url": source.url,
                "retrieved": "2026-12-07T12:00:00Z",
                "sha256": "b" * 64,
                "bytes": 100,
            }
            for source in NATURAL_EARTH_TRANSPORT_SOURCES
        ]
        self.records = [
            (
                TRANSPORT_SOURCE_IDS[0],
                "road",
                [
                    (
                        {"name": "Strada", "featurecla": "Road", "scalerank": 3},
                        LineString([(-2.0, 2.0), (12.0, 2.0)]),
                    )
                ],
            ),
            (
                TRANSPORT_SOURCE_IDS[1],
                "rail",
                [
                    (
                        {"name": "", "featurecla": "Railroad", "scalerank": 4},
                        LineString([(2.0, -2.0), (2.0, 12.0)]),
                    )
                ],
            ),
        ]

    def test_collection_clips_and_validates_transport_with_provenance(self):
        collection = build_transport_collection(
            self.bounds,
            self.records,
            self.hexes_hash,
            self.source_files,
        )

        validate_transport_collection(
            collection,
            self.hexes_hash,
            self.source_files,
        )
        self.assertEqual(len(collection["features"]), 2)
        self.assertEqual(collection["features"][0]["properties"]["name"], "Strada")
        for feature in collection["features"]:
            min_x, min_y, max_x, max_y = shape(feature["geometry"]).bounds
            self.assertGreaterEqual(min_x, 0)
            self.assertGreaterEqual(min_y, 0)
            self.assertLessEqual(max_x, 10)
            self.assertLessEqual(max_y, 10)

    def test_validator_rejects_stale_source_hash_and_world_hash(self):
        collection = build_transport_collection(
            self.bounds,
            self.records,
            self.hexes_hash,
            self.source_files,
        )
        changed_sources = [dict(record) for record in self.source_files]
        changed_sources[0]["sha256"] = "c" * 64
        with self.assertRaisesRegex(ValueError, "provenienza fonte"):
            validate_transport_collection(
                collection,
                self.hexes_hash,
                changed_sources,
            )
        with self.assertRaisesRegex(ValueError, "struttura, fonti o hash"):
            validate_transport_collection(
                collection,
                "d" * 64,
                self.source_files,
            )

    def test_collection_requires_roads_and_railways(self):
        with self.assertRaisesRegex(ValueError, "dati infrastrutturali vuoti"):
            build_transport_collection(
                self.bounds,
                self.records[:1],
                self.hexes_hash,
                self.source_files,
            )

    def test_road_overlay_excludes_ferry_routes(self):
        self.records[0][2].append(
            (
                {"featurecla": "Ferry"},
                LineString([(1.0, 1.0), (9.0, 9.0)]),
            )
        )

        collection = build_transport_collection(
            self.bounds,
            self.records,
            self.hexes_hash,
            self.source_files,
        )

        self.assertTrue(
            all(
                feature["properties"]["feature_class"] != "Ferry"
                for feature in collection["features"]
            )
        )


if __name__ == "__main__":
    unittest.main()
