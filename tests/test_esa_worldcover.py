import json
import tempfile
import unittest
import warnings
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np

from scripts.sources.esa_worldcover import (
    dominant_land_cover,
    sample_land_cover_points,
    worldcover_tile_url,
)


class EsaWorldCoverTests(unittest.TestCase):
    def test_dominant_class_ignores_missing_and_breaks_ties_by_class_code(self):
        self.assertEqual(
            dominant_land_cover([20, 10, 20, 10, None]),
            10,
        )
        self.assertEqual(dominant_land_cover([None, None]), 0)

    def test_tile_url_is_versioned_and_rejects_malformed_tile_ids(self):
        self.assertEqual(
            worldcover_tile_url("N42E009"),
            (
                "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/"
                "map/ESA_WorldCover_10m_2021_v200_N42E009_Map.tif"
            ),
        )
        with self.assertRaisesRegex(ValueError, "identificativo tile"):
            worldcover_tile_url("N42E09")

    def test_sampling_reads_remote_tile_and_preserves_nodata(self):
        grid_data = {
            "type": "FeatureCollection",
            "crs": {
                "type": "name",
                "properties": {"name": "urn:ogc:def:crs:OGC:1.3:CRS84"},
            },
            "features": [
                {
                    "type": "Feature",
                    "properties": {"ll_tile": "N42E009"},
                    "geometry": {
                        "type": "Polygon",
                        "coordinates": [
                            [[9, 42], [12, 42], [12, 45], [9, 45], [9, 42]]
                        ],
                    },
                }
            ],
        }
        with tempfile.TemporaryDirectory() as temporary_directory:
            grid_path = Path(temporary_directory) / "grid.geojson"
            grid_path.write_text(json.dumps(grid_data), encoding="utf-8")
            dataset = MagicMock()
            dataset.count = 1
            dataset.crs.to_epsg.return_value = 4326
            dataset.dtypes = ("uint8",)
            dataset.sample.return_value = iter(
                [
                    np.ma.array([0], mask=[True]),
                    np.array([80], dtype=np.uint8),
                ]
            )
            with (
                patch("rasterio.open") as open_raster,
                warnings.catch_warnings(record=True) as caught,
            ):
                open_raster.return_value.__enter__.return_value = dataset
                warnings.simplefilter("always")
                values, tiles = sample_land_cover_points(
                    [(10.0, 43.0), (11.0, 44.0), (13.0, 44.0)],
                    grid_path,
                )

        self.assertEqual(values, [None, 80, None])
        self.assertEqual(tiles, ["N42E009"])
        self.assertTrue(open_raster.call_args.args[0].startswith("/vsicurl/https://"))
        self.assertEqual(caught, [])


if __name__ == "__main__":
    unittest.main()
