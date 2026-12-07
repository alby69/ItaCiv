"""Normalize validated municipal population records for downstream pipeline steps."""

from __future__ import annotations

import gzip
import io
import json
from pathlib import Path

from scripts.check_municipal_population import (
    DEFAULT_BOUNDARIES,
    DEFAULT_CROSSWALK,
    DEFAULT_POPULATION,
    DEFAULT_REGIONAL_CSV,
    ValidationReport,
    load_code_crosswalk,
    load_municipality_boundaries,
    read_municipal_population_rows,
    validate_population_rows,
)
from scripts.core.io import atomic_binary_writer
from scripts.build_population_geojson import load_population_csv


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT = ROOT / "data/interim/population_municipal_2026.jsonl.gz"
INTERIM_FIELDS = (
    "codice_comune",
    "codice_regione",
    "comune",
    "eta",
    "maschi",
    "femmine",
    "totale",
)


def build_interim_population(
    population_archive: Path = DEFAULT_POPULATION,
    crosswalk_archive: Path = DEFAULT_CROSSWALK,
    boundaries_archive: Path = DEFAULT_BOUNDARIES,
    regional_csv: Path = DEFAULT_REGIONAL_CSV,
    output: Path = DEFAULT_OUTPUT,
) -> ValidationReport:
    crosswalk = load_code_crosswalk(crosswalk_archive)
    boundaries = load_municipality_boundaries(boundaries_archive)
    regional_data = load_population_csv(regional_csv)
    report = validate_population_rows(
        read_municipal_population_rows(population_archive),
        crosswalk,
        boundaries,
        regional_data,
    )

    with atomic_binary_writer(output) as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", filename="", mtime=0) as compressed:
            text = io.TextIOWrapper(compressed, encoding="utf-8", newline="")
            try:
                for row in read_municipal_population_rows(population_archive):
                    if not row:
                        continue
                    if len(row) == 1 and row[0].strip().casefold().startswith("nota:"):
                        continue
                    source_code, _, age, males, females, total = (
                        value.strip() for value in row
                    )
                    code = crosswalk.get(source_code, source_code)
                    name, region_code = boundaries[code]
                    record = {
                        "codice_comune": code,
                        "codice_regione": f"{region_code:02d}",
                        "comune": name,
                        "eta": int(age),
                        "maschi": int(males),
                        "femmine": int(females),
                        "totale": int(total),
                    }
                    text.write(
                        json.dumps(
                            record,
                            ensure_ascii=False,
                            separators=(",", ":"),
                            allow_nan=False,
                        )
                        + "\n"
                    )
                text.flush()
            finally:
                text.detach()

    return report


def validate_interim_population(
    path: Path,
    boundaries_archive: Path = DEFAULT_BOUNDARIES,
    regional_csv: Path = DEFAULT_REGIONAL_CSV,
) -> ValidationReport:
    boundaries = load_municipality_boundaries(boundaries_archive)
    regional_data = load_population_csv(regional_csv)

    def rows():
        with gzip.open(path, "rt", encoding="utf-8", newline="") as source:
            for line_number, line in enumerate(source, start=1):
                record = json.loads(line)
                if not isinstance(record, dict) or set(record) != set(INTERIM_FIELDS):
                    raise ValueError(f"{path}:{line_number}: record JSON non valido")
                code = record["codice_comune"]
                if not isinstance(code, str) or code not in boundaries:
                    raise ValueError(f"{path}:{line_number}: codice comunale non valido")
                boundary_name, region_code = boundaries[code]
                if (
                    record["comune"] != boundary_name
                    or record["codice_regione"] != f"{region_code:02d}"
                ):
                    raise ValueError(
                        f"{path}:{line_number}: comune o regione non coerente col codice"
                    )
                numeric_fields = ("eta", "maschi", "femmine", "totale")
                if any(type(record[field]) is not int for field in numeric_fields):
                    raise ValueError(f"{path}:{line_number}: valore numerico non intero")
                yield [
                    code,
                    boundary_name,
                    str(record["eta"]),
                    str(record["maschi"]),
                    str(record["femmine"]),
                    str(record["totale"]),
                ]

    try:
        return validate_population_rows(rows(), {}, boundaries, regional_data)
    except (OSError, EOFError) as error:
        raise ValueError(f"{path}: interim gzip non leggibile") from error
