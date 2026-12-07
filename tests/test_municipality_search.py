import json
import tempfile
import unittest
import zipfile
from pathlib import Path

import shapefile
from pyproj import Transformer

from scripts.build.municipality_search import (
    build_municipality_search_index,
    validate_municipality_search_index,
)


class MunicipalitySearchIndexTests(unittest.TestCase):
    def create_boundaries(self, directory: Path) -> Path:
        stem = directory / "municipalities"
        writer = shapefile.Writer(
            str(stem),
            shapeType=shapefile.POLYGON,
            encoding="utf-8",
        )
        writer.field("PRO_COM_T", "C", size=6)
        writer.field("COMUNE", "C", size=50)
        writer.field("COD_REG", "N", size=2)
        to_projected = Transformer.from_crs(
            "EPSG:4326",
            "EPSG:32632",
            always_xy=True,
        )
        ring = list(reversed([
            to_projected.transform(longitude, latitude)
            for longitude, latitude in (
                (7.5, 45.0),
                (7.6, 45.0),
                (7.6, 45.1),
                (7.5, 45.1),
                (7.5, 45.0),
            )
        ]))
        writer.poly([ring])
        writer.record("001001", "Agliè", 1)
        writer.close()

        archive_path = directory / "boundaries.zip"
        with zipfile.ZipFile(archive_path, "w") as archive:
            for suffix in (".shp", ".shx", ".dbf"):
                archive.write(
                    stem.with_suffix(suffix),
                    f"Com01012026_g/Com01012026_g_WGS84{suffix}",
                )
        return archive_path

    def test_build_and_validate_uses_a_point_inside_each_municipality(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            boundaries = self.create_boundaries(directory)
            output = directory / "municipality-search.json"

            index = build_municipality_search_index(
                boundaries,
                output,
                expected_count=1,
            )
            validated = validate_municipality_search_index(
                output,
                boundaries,
                expected_count=1,
            )

            self.assertEqual(index, validated)
            self.assertEqual(index["features"][0]["code"], "001001")
            self.assertEqual(index["features"][0]["name"], "Agliè")
            longitude, latitude = index["features"][0]["coordinates"]
            self.assertTrue(7.5 <= longitude <= 7.6)
            self.assertTrue(45.0 <= latitude <= 45.1)
            self.assertEqual(json.loads(output.read_text(encoding="utf-8")), index)

    def test_build_rejects_an_unexpected_municipality_count(self) -> None:
        with tempfile.TemporaryDirectory() as temporary_directory:
            directory = Path(temporary_directory)
            boundaries = self.create_boundaries(directory)
            with self.assertRaisesRegex(ValueError, "attesi 2 comuni"):
                build_municipality_search_index(
                    boundaries,
                    output=None,
                    expected_count=2,
                )


if __name__ == "__main__":
    unittest.main()
