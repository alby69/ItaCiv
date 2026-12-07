import csv
import gzip
import io
import json
import tempfile
import unittest
import zipfile
from pathlib import Path

import shapefile

from scripts.build.municipal_population import (
    INTERIM_FIELDS,
    build_interim_population,
    validate_interim_population,
)


def create_fixture_sources(root: Path) -> tuple[Path, Path, Path, Path]:
    population_archive = root / "population.zip"
    crosswalk_archive = root / "crosswalk.zip"
    boundaries_archive = root / "boundaries.zip"
    regional_csv = root / "regional.csv"

    ages = {age: (0, 0, 0) for age in range(101)}
    ages[0] = (1, 2, 3)

    population_text = io.StringIO()
    population_writer = csv.writer(population_text, delimiter=";", lineterminator="\n")
    population_writer.writerow(["Popolazione residente 2026"])
    population_writer.writerow(
        ["Codice comune", "Comune", "Età", "Totale maschi", "Totale femmine", "Totale"]
    )
    for age, values in ages.items():
        population_writer.writerow(["090003", "Alghero", age, *values])
    population_writer.writerow(["090003", "Alghero", 999, 1, 2, 3])
    population_writer.writerow(["Nota: stato civile in corso di validazione"])
    with zipfile.ZipFile(population_archive, "w") as archive:
        archive.writestr(
            "POSAS_2026_it_Comuni.csv",
            population_text.getvalue().encode("utf-8-sig"),
        )

    crosswalk_text = io.StringIO()
    crosswalk_writer = csv.writer(crosswalk_text, delimiter=";", lineterminator="\n")
    crosswalk_writer.writerow(["Raccordo codici comunali"])
    crosswalk_writer.writerow(
        [
            "Denominazione Provincia",
            "Codice Comune",
            "Codice Comune precedente",
        ]
    )
    crosswalk_writer.writerow(["Città metropolitana di Sassari", "112001", "090003"])
    with zipfile.ZipFile(crosswalk_archive, "w") as archive:
        archive.writestr("crosswalk.csv", crosswalk_text.getvalue().encode("cp1252"))

    shape_root = root / "Com01012026_g"
    shape_root.mkdir()
    shape_stem = shape_root / "Com01012026_g_WGS84"
    writer = shapefile.Writer(str(shape_stem), shapeType=shapefile.POLYGON)
    writer.field("PRO_COM_T", "C", size=6)
    writer.field("COMUNE", "C", size=30)
    writer.field("COD_REG", "N", size=2, decimal=0)
    writer.poly([[(0, 0), (1, 0), (1, 1), (0, 1), (0, 0)]])
    writer.record("112001", "Alghero", 20)
    writer.close()
    with zipfile.ZipFile(boundaries_archive, "w") as archive:
        for extension in ("shp", "shx", "dbf"):
            path = shape_stem.with_suffix(f".{extension}")
            archive.write(
                path,
                f"Com01012026_g/Com01012026_g_WGS84.{extension}",
            )

    with regional_csv.open("w", encoding="utf-8", newline="") as output:
        writer = csv.writer(output, delimiter=";", lineterminator="\n")
        writer.writerow(
            ["Codice regione", "Regione", "Età", "Totale maschi", "Totale femmine", "Totale"]
        )
        for age, values in ages.items():
            writer.writerow([20, "Sardegna", age, *values])
        writer.writerow([20, "Sardegna", 999, 1, 2, 3])

    return population_archive, crosswalk_archive, boundaries_archive, regional_csv


class MunicipalPopulationPipelineTests(unittest.TestCase):
    def test_interim_uses_current_codes_and_is_deterministic(self):
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            population, crosswalk, boundaries, regional = create_fixture_sources(root)
            first_output = root / "interim-one.jsonl.gz"
            second_output = root / "interim-two.jsonl.gz"

            report = build_interim_population(
                population,
                crosswalk,
                boundaries,
                regional,
                first_output,
            )
            build_interim_population(
                population,
                crosswalk,
                boundaries,
                regional,
                second_output,
            )

            self.assertEqual(report.municipality_count, 1)
            self.assertEqual(report.crosswalked_municipality_count, 1)
            self.assertEqual(first_output.read_bytes(), second_output.read_bytes())
            with gzip.open(first_output, "rt", encoding="utf-8", newline="") as source:
                rows = [json.loads(line) for line in source]
            self.assertEqual(tuple(rows[0]), INTERIM_FIELDS)
            self.assertEqual(
                rows[0],
                {
                    "codice_comune": "112001",
                    "codice_regione": "20",
                    "comune": "Alghero",
                    "eta": 0,
                    "maschi": 1,
                    "femmine": 2,
                    "totale": 3,
                },
            )
            self.assertEqual(len(rows), 102)
            self.assertEqual(rows[-1]["eta"], 999)
            interim_report = validate_interim_population(first_output, boundaries, regional)
            self.assertEqual(interim_report.municipality_count, report.municipality_count)
            self.assertEqual(interim_report.source_record_count, report.source_record_count)
            self.assertEqual(interim_report.national_population, report.national_population)
            self.assertEqual(interim_report.regional_population, report.regional_population)


if __name__ == "__main__":
    unittest.main()
