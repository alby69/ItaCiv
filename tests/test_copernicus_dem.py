import tempfile
import unittest
import warnings
from pathlib import Path
from unittest.mock import MagicMock, patch

import numpy as np

from scripts.sources.copernicus_dem import (
    _tile_names,
    sample_elevation_points,
    tile_name,
)


class CopernicusDemTests(unittest.TestCase):
    def test_tile_name_uses_floor_for_negative_coordinates(self):
        self.assertEqual(
            tile_name(-0.2, -0.2),
            "Copernicus_DSM_COG_30_S01_00_W001_00_DEM",
        )

    def test_tile_names_filters_by_bounds_and_ignores_invalid_entries(self):
        selected = _tile_names(
            "\n".join(
                [
                    "Copernicus_DSM_COG_30_N45_00_E009_00_DEM",
                    "Copernicus_DSM_COG_30_N44_00_E008_00_DEM",
                    "not-a-tile",
                ]
            ),
            (9.0, 45.0, 10.0, 46.0),
        )

        self.assertEqual(selected, ["Copernicus_DSM_COG_30_N45_00_E009_00_DEM"])

    def test_sampling_skips_masked_pixels_without_warning(self):
        with tempfile.TemporaryDirectory() as temporary_directory:
            tile_dir = Path(temporary_directory)
            tile_path = (
                tile_dir
                / "Copernicus_DSM_COG_30_N45_00_E009_00_DEM.tif"
            )
            tile_path.touch()
            dataset = MagicMock()
            dataset.nodata = -9999
            dataset.sample.return_value = iter(
                [
                    np.ma.array([0.0], mask=[True]),
                    np.array([12.5]),
                ]
            )

            with (
                patch(
                    "scripts.sources.copernicus_dem._validate_tile"
                ),
                patch("rasterio.open") as open_raster,
                warnings.catch_warnings(record=True) as caught,
            ):
                open_raster.return_value.__enter__.return_value = dataset
                warnings.simplefilter("always")
                values = sample_elevation_points(
                    [(9.5, 45.5), (9.6, 45.6)],
                    tile_dir,
                )

        self.assertEqual(values, [None, 12.5])
        self.assertTrue(dataset.sample.call_args.kwargs["masked"])
        self.assertEqual(caught, [])


if __name__ == "__main__":
    unittest.main()
