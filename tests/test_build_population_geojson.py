import unittest
from pathlib import Path

from pyproj import Transformer

from scripts.build_population_geojson import (
    DEFAULT_CSV,
    load_population_csv,
    validate_region,
    _transform_coordinates,
)


class PopulationGeoJsonTests(unittest.TestCase):
    def test_source_data_totals_are_not_double_counted(self):
        regions = load_population_csv(DEFAULT_CSV)

        self.assertEqual(len(regions), 20)
        self.assertEqual(
            sum(region["total"][2] for region in regions.values()),
            58_942_828,
        )
        abruzzo = regions[13]
        self.assertEqual(abruzzo["total"][2], 1_267_222)
        self.assertEqual(sum(row[2] for row in abruzzo["ages"].values()), 1_267_222)

    def test_inconsistent_total_is_rejected(self):
        invalid_region = {
            "name": "Test",
            "ages": {age: (0, 0, 0) for age in range(101)},
            "total": (0, 0, 1),
        }

        with self.assertRaisesRegex(ValueError, "sommano"):
            validate_region(invalid_region)

    def test_projected_coordinates_are_transformed_to_longitude_latitude(self):
        transformer = Transformer.from_crs("EPSG:32632", "EPSG:4326", always_xy=True)
        geometry = _transform_coordinates(
            [[(500_000, 4_500_000), (500_100, 4_500_000)]],
            transformer,
        )
        longitude, latitude = geometry[0][0]

        self.assertAlmostEqual(longitude, 9.0, places=5)
        self.assertAlmostEqual(latitude, 40.65, places=1)


if __name__ == "__main__":
    unittest.main()
