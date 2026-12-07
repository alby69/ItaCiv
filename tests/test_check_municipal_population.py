import tempfile
import unittest
import zipfile
from pathlib import Path

from scripts.check_municipal_population import (
    load_code_crosswalk,
    validate_population_rows,
)


def make_population_fixture():
    ages = {age: (0, 0, 0) for age in range(101)}
    ages[0] = (1, 2, 3)
    regional_data = {20: {"ages": ages, "total": (1, 2, 3)}}
    boundaries = {"112001": ("Alghero", 20)}
    rows = [
        ["090003", "Alghero", str(age), str(values[0]), str(values[1]), str(values[2])]
        for age, values in ages.items()
    ]
    rows.append(["090003", "Alghero", "999", "1", "2", "3"])
    return rows, regional_data, boundaries


class MunicipalPopulationTests(unittest.TestCase):
    def test_sardinia_crosswalk_uses_previous_and_current_codes(self):
        content = (
            "Codici statistici e denominazioni dell’unità amministrativa\n"
            "Denominazione Provincia;Codice Provincia;Codice Comune;"
            "Denominazione Comune;Codice Comune precedente;"
            "Codice Provincia precedente;Denominazione precedente\n"
            "Città metropolitana di Sassari;312;112001;Alghero;090003;090;Sassari\n"
        ).encode("cp1252")
        with tempfile.TemporaryDirectory() as directory:
            archive_path = Path(directory) / "crosswalk.zip"
            with zipfile.ZipFile(archive_path, "w") as archive:
                archive.writestr("crosswalk.csv", content)

            self.assertEqual(load_code_crosswalk(archive_path), {"090003": "112001"})

    def test_all_ages_and_regional_totals_reconcile_after_code_mapping(self):
        rows, regional_data, boundaries = make_population_fixture()

        report = validate_population_rows(
            rows,
            {"090003": "112001"},
            boundaries,
            regional_data,
        )

        self.assertEqual(report.municipality_count, 1)
        self.assertEqual(report.source_record_count, 102)
        self.assertEqual(report.crosswalked_municipality_count, 1)
        self.assertEqual(report.national_population, 3)
        self.assertEqual(report.regional_population, {20: 3})

    def test_missing_age_class_is_rejected(self):
        rows, regional_data, boundaries = make_population_fixture()
        rows.pop(100)

        with self.assertRaisesRegex(ValueError, "classi d'età"):
            validate_population_rows(rows, {"090003": "112001"}, boundaries, regional_data)

    def test_sex_totals_must_match_each_record_total(self):
        rows, regional_data, boundaries = make_population_fixture()
        rows[-1] = ["090003", "Alghero", "999", "1", "2", "4"]

        with self.assertRaisesRegex(ValueError, "maschi \\+ femmine"):
            validate_population_rows(rows, {"090003": "112001"}, boundaries, regional_data)

    def test_missing_boundary_match_is_rejected(self):
        rows, regional_data, boundaries = make_population_fixture()
        boundaries.clear()

        with self.assertRaisesRegex(ValueError, "assente dai confini"):
            validate_population_rows(rows, {"090003": "112001"}, boundaries, regional_data)

    def test_regional_reference_mismatch_is_rejected(self):
        rows, regional_data, boundaries = make_population_fixture()
        regional_data[20]["total"] = (1, 2, 4)

        with self.assertRaisesRegex(ValueError, "non riconciliato"):
            validate_population_rows(rows, {"090003": "112001"}, boundaries, regional_data)


if __name__ == "__main__":
    unittest.main()
