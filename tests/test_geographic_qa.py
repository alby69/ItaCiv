import unittest

from pyproj import Transformer

from scripts.build.geographic_qa import (
    GeographicLandmark,
    validate_geographic_landmarks,
)


def make_world():
    easting, northing = Transformer.from_crs(
        "EPSG:4326",
        "EPSG:3035",
        always_xy=True,
    ).transform(12.5, 42.5)
    return {
        "crs": "EPSG:3035",
        "origin_m": {"easting": easting, "northing": northing},
        "grid": {"radius_km": 5.0, "cols": 1, "rows": 1},
        "regions": [
            {"code": f"{code:02d}", "name": f"Regione {code}"}
            for code in range(1, 21)
        ],
        "owner_region": [0],
        "land_area_km2": [1.0],
        "cover": [80],
        "elevation_m": [1500],
    }


class GeographicQualityTests(unittest.TestCase):
    def test_quality_report_checks_landmark_categories(self):
        landmarks = (
            GeographicLandmark("Isola test", 12.5, 42.5, "island", "01"),
            GeographicLandmark("Costa test", 12.5, 42.5, "coast", "01"),
            GeographicLandmark(
                "Laguna test",
                12.5,
                42.5,
                "lagoon",
                "01",
                expected_cover=80,
            ),
            GeographicLandmark(
                "Monte test",
                12.5,
                42.5,
                "mountain",
                minimum_elevation_m=1000,
            ),
        )

        report = validate_geographic_landmarks(make_world(), landmarks)

        self.assertEqual(
            report,
            {"island": 1, "coast": 1, "lagoon": 1, "mountain": 1},
        )

    def test_quality_check_rejects_a_missing_island_cell(self):
        world = make_world()
        world["owner_region"] = [-1]
        world["land_area_km2"] = [0.0]
        landmark = GeographicLandmark("Isola test", 12.5, 42.5, "island", "01")

        with self.assertRaisesRegex(ValueError, "non ricade in una cella italiana"):
            validate_geographic_landmarks(world, (landmark,))

    def test_quality_check_rejects_lagoon_or_mountain_data_loss(self):
        world = make_world()
        world["cover"] = [40]
        lagoon = GeographicLandmark(
            "Laguna test",
            12.5,
            42.5,
            "lagoon",
            "01",
            expected_cover=80,
        )
        with self.assertRaisesRegex(ValueError, "copertura inattesa"):
            validate_geographic_landmarks(world, (lagoon,))

        world["elevation_m"] = [None]
        mountain = GeographicLandmark(
            "Monte test",
            12.5,
            42.5,
            "mountain",
            minimum_elevation_m=1000,
        )
        with self.assertRaisesRegex(ValueError, "quota insufficiente"):
            validate_geographic_landmarks(world, (mountain,))


if __name__ == "__main__":
    unittest.main()
