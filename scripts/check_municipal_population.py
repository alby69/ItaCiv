#!/usr/bin/env python3
"""Validate ISTAT municipal population against 2026 administrative boundaries."""

from __future__ import annotations

import argparse
import csv
import io
import zipfile
from collections import defaultdict
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any, Iterable

import shapefile

from scripts.build_population_geojson import load_population_csv


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_POPULATION = ROOT / "data/raw/POSAS_2026_it_Tutti_i_file.zip"
DEFAULT_CROSSWALK = ROOT / "data/raw/Codici_unita_amministrative_Sardegna.zip"
DEFAULT_BOUNDARIES = ROOT / "data/raw/Limiti01012026_g.zip"
DEFAULT_REGIONAL_CSV = ROOT / "data/raw/file_POSAS_2026_it_Regioni.csv"
MUNICIPAL_CSV_SUFFIX = "POSAS_2026_it_Comuni.csv"
BOUNDARY_STEM = "Com01012026_g/Com01012026_g_WGS84"
AGE_CODES = range(101)
TOTAL_AGE_CODE = 999
EXPECTED_AGE_MASK = (1 << len(AGE_CODES)) - 1


@dataclass
class _Municipality:
    name: str
    age_mask: int = 0
    age_sums: list[int] = field(default_factory=lambda: [0, 0, 0])
    total: tuple[int, int, int] | None = None


@dataclass(frozen=True)
class ValidationReport:
    municipality_count: int
    source_record_count: int
    crosswalked_municipality_count: int
    national_population: int
    regional_population: dict[int, int]


def _normalized_header(value: str) -> str:
    return " ".join(value.replace("\n", " ").split()).casefold()


def load_code_crosswalk(path: Path) -> dict[str, str]:
    """Load ISTAT's previous-to-current Sardinia municipality code mapping."""
    try:
        with zipfile.ZipFile(path) as archive:
            member = next(name for name in archive.namelist() if name.endswith(".csv"))
            with archive.open(member) as binary:
                text = io.TextIOWrapper(binary, encoding="cp1252", newline="")
                reader = csv.reader(text, delimiter=";")
                next(reader, None)  # Descriptive title row.
                headers = next(reader, None)
                if headers is None:
                    raise ValueError(f"{path}: intestazione del raccordo mancante")
                columns = {
                    _normalized_header(value): index
                    for index, value in enumerate(headers)
                }
                old_key = "codice comune precedente"
                new_key = "codice comune"
                if old_key not in columns or new_key not in columns:
                    raise ValueError(f"{path}: colonne dei codici comunali inattese")

                crosswalk: dict[str, str] = {}
                current_codes: set[str] = set()
                for line_number, row in enumerate(reader, start=3):
                    if not row or not any(value.strip() for value in row):
                        continue
                    old_code = row[columns[old_key]].strip()
                    new_code = row[columns[new_key]].strip()
                    if not old_code or not new_code:
                        raise ValueError(
                            f"{path}:{line_number}: codice precedente o attuale mancante"
                        )
                    if len(old_code) != 6 or not old_code.isdigit():
                        raise ValueError(f"{path}:{line_number}: codice precedente non valido")
                    if len(new_code) != 6 or not new_code.isdigit():
                        raise ValueError(f"{path}:{line_number}: codice attuale non valido")
                    if old_code in crosswalk:
                        raise ValueError(f"{path}:{line_number}: codice precedente duplicato")
                    if new_code in current_codes:
                        raise ValueError(f"{path}:{line_number}: codice attuale duplicato")
                    crosswalk[old_code] = new_code
                    current_codes.add(new_code)
    except StopIteration as error:
        raise ValueError(f"{path}: CSV del raccordo ISTAT non trovato") from error

    if not crosswalk:
        raise ValueError(f"{path}: raccordo ISTAT vuoto")
    return crosswalk


def load_municipality_boundaries(path: Path) -> dict[str, tuple[str, int]]:
    """Return boundary code -> (official municipality name, ISTAT region code)."""
    try:
        with zipfile.ZipFile(path) as archive:
            stem = BOUNDARY_STEM
            reader = shapefile.Reader(
                shp=io.BytesIO(archive.read(f"{stem}.shp")),
                shx=io.BytesIO(archive.read(f"{stem}.shx")),
                dbf=io.BytesIO(archive.read(f"{stem}.dbf")),
                encoding="utf-8",
            )
            try:
                field_names = [field[0] for field in reader.fields[1:]]
                required = {"PRO_COM_T", "COMUNE", "COD_REG"}
                if not required.issubset(field_names):
                    raise ValueError(
                        f"{path}: campi mancanti nei confini comunali "
                        f"({sorted(required - set(field_names))})"
                    )

                boundaries: dict[str, tuple[str, int]] = {}
                for shape_record in reader.iterShapeRecords():
                    record = dict(zip(field_names, shape_record.record))
                    code = str(record["PRO_COM_T"]).strip().zfill(6)
                    if len(code) != 6 or not code.isdigit():
                        raise ValueError(f"{path}: codice comunale non valido {code!r}")
                    if code in boundaries:
                        raise ValueError(f"{path}: codice comunale duplicato {code}")
                    boundaries[code] = (str(record["COMUNE"]).strip(), int(record["COD_REG"]))
            finally:
                reader.close()
    except KeyError as error:
        raise ValueError(f"{path}: layer comunale ISTAT 2026 incompleto") from error

    if not boundaries:
        raise ValueError(f"{path}: nessun confine comunale trovato")
    return boundaries


def read_municipal_population_rows(path: Path) -> Iterable[list[str]]:
    """Stream municipal records from the ISTAT all-files archive."""
    try:
        with zipfile.ZipFile(path) as archive:
            member = next(
                name for name in archive.namelist() if name.endswith(MUNICIPAL_CSV_SUFFIX)
            )
            with archive.open(member) as binary:
                text = io.TextIOWrapper(binary, encoding="utf-8-sig", newline="")
                reader = csv.reader(text, delimiter=";")
                for row in reader:
                    if row and row[0].strip().casefold() == "codice comune":
                        break
                else:
                    raise ValueError(f"{path}: intestazione 'Codice comune' non trovata")
                yield from reader
    except StopIteration as error:
        raise ValueError(f"{path}: file POSAS comunale non trovato") from error


def validate_population_rows(
    rows: Iterable[list[str]],
    crosswalk: dict[str, str],
    boundaries: dict[str, tuple[str, int]],
    regional_data: dict[int, dict[str, Any]],
) -> ValidationReport:
    """Check municipal records, code coverage, age totals and regional reconciliation."""
    municipalities: dict[str, _Municipality] = {}
    seen_source_codes: set[str] = set()
    used_crosswalk_codes: set[str] = set()
    regional_sums: dict[int, dict[str, Any]] = defaultdict(
        lambda: {"ages": {}, "total": [0, 0, 0]}
    )
    source_record_count = 0

    for line_number, row in enumerate(rows, start=1):
        if not row:
            continue
        if len(row) == 1 and row[0].strip().casefold().startswith("nota:"):
            continue
        if len(row) != 6:
            raise ValueError(
                f"riga {line_number}: attese 6 colonne, trovate {len(row)}"
            )

        source_code, name, age_text, male_text, female_text, total_text = (
            value.strip() for value in row
        )
        if len(source_code) != 6 or not source_code.isdigit() or not name:
            raise ValueError(f"riga {line_number}: codice comunale o nome non valido")
        try:
            age = int(age_text)
            values = (int(male_text), int(female_text), int(total_text))
        except ValueError as error:
            raise ValueError(f"riga {line_number}: valore numerico non valido") from error
        if min(values) < 0:
            raise ValueError(f"riga {line_number}: conteggio negativo")
        if values[0] + values[1] != values[2]:
            raise ValueError(f"riga {line_number}: maschi + femmine non coincide col totale")
        if age != TOTAL_AGE_CODE and age not in AGE_CODES:
            raise ValueError(f"riga {line_number}: classe d'età inattesa {age}")

        seen_source_codes.add(source_code)
        code = crosswalk.get(source_code, source_code)
        if source_code in crosswalk:
            used_crosswalk_codes.add(source_code)
        if code not in boundaries:
            raise ValueError(
                f"riga {line_number}: codice ISTAT {source_code} "
                f"(ricodificato {code}) assente dai confini"
            )
        region_code = boundaries[code][1]
        if region_code not in regional_data:
            raise ValueError(f"riga {line_number}: regione ISTAT {region_code} senza riferimento")

        municipality = municipalities.setdefault(code, _Municipality(name=name))
        if municipality.name != name:
            raise ValueError(f"riga {line_number}: nomi diversi per il codice {source_code}")
        source_record_count += 1

        if age == TOTAL_AGE_CODE:
            if municipality.total is not None:
                raise ValueError(f"riga {line_number}: totale duplicato per {source_code}")
            municipality.total = values
            region_total = regional_sums[region_code]["total"]
            for index, value in enumerate(values):
                region_total[index] += value
        else:
            age_bit = 1 << age
            if municipality.age_mask & age_bit:
                raise ValueError(
                    f"riga {line_number}: età {age} duplicata per {source_code}"
                )
            municipality.age_mask |= age_bit
            for index, value in enumerate(values):
                municipality.age_sums[index] += value
                age_sum = regional_sums[region_code]["ages"].setdefault(
                    age, [0, 0, 0]
                )
                age_sum[index] += value

    if not municipalities:
        raise ValueError("nessun record comunale POSAS trovato")
    if missing_codes := boundaries.keys() - municipalities.keys():
        raise ValueError(f"comuni senza record POSAS: {sorted(missing_codes)[:10]}")
    if extra_codes := municipalities.keys() - boundaries.keys():
        raise ValueError(f"codici POSAS senza confine: {sorted(extra_codes)[:10]}")
    if unused_crosswalk := crosswalk.keys() - seen_source_codes:
        raise ValueError(
            f"codici del raccordo non presenti nei dati POSAS: "
            f"{sorted(unused_crosswalk)[:10]}"
        )

    for code, municipality in municipalities.items():
        if municipality.age_mask != EXPECTED_AGE_MASK:
            raise ValueError(f"{code}: classi d'età mancanti o duplicate")
        if municipality.total is None:
            raise ValueError(f"{code}: totale comunale (codice età 999) mancante")
        if tuple(municipality.age_sums) != municipality.total:
            raise ValueError(f"{code}: classi d'età non riconciliano col totale comunale")

    if regional_sums.keys() != regional_data.keys():
        raise ValueError(
            "regioni presenti nei dati comunali diverse dal CSV regionale "
            f"(comunali: {sorted(regional_sums)}, regionali: {sorted(regional_data)})"
        )
    for region_code, region in regional_data.items():
        aggregated = regional_sums[region_code]
        if tuple(aggregated["total"]) != region["total"]:
            raise ValueError(f"regione {region_code}: totale comunale non riconciliato")
        if set(aggregated["ages"]) != set(AGE_CODES):
            raise ValueError(f"regione {region_code}: classi d'età aggregate incomplete")
        for age in AGE_CODES:
            if tuple(aggregated["ages"][age]) != region["ages"][age]:
                raise ValueError(
                    f"regione {region_code}, età {age}: totale comunale non riconciliato"
                )

    regional_population = {
        code: int(values["total"][2]) for code, values in regional_sums.items()
    }
    return ValidationReport(
        municipality_count=len(municipalities),
        source_record_count=source_record_count,
        crosswalked_municipality_count=len(used_crosswalk_codes),
        national_population=sum(regional_population.values()),
        regional_population=regional_population,
    )


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--population", type=Path, default=DEFAULT_POPULATION)
    parser.add_argument("--crosswalk", type=Path, default=DEFAULT_CROSSWALK)
    parser.add_argument("--boundaries", type=Path, default=DEFAULT_BOUNDARIES)
    parser.add_argument("--regional-csv", type=Path, default=DEFAULT_REGIONAL_CSV)
    args = parser.parse_args()

    try:
        crosswalk = load_code_crosswalk(args.crosswalk)
        boundaries = load_municipality_boundaries(args.boundaries)
        regional_data = load_population_csv(args.regional_csv)
        report = validate_population_rows(
            read_municipal_population_rows(args.population),
            crosswalk,
            boundaries,
            regional_data,
        )
    except (
        OSError,
        ValueError,
        zipfile.BadZipFile,
        shapefile.ShapefileException,
    ) as error:
        parser.error(str(error))

    print(
        f"OK: {report.municipality_count:,} comuni, "
        f"{report.source_record_count:,} record, "
        f"{report.crosswalked_municipality_count:,} codici ricondotti."
    )
    print(f"Popolazione nazionale riconciliata: {report.national_population:,}".replace(",", "."))
    regional_totals = ", ".join(
        f"{code:02d}={population:,}".replace(",", ".")
        for code, population in sorted(report.regional_population.items())
    )
    print(f"Totali per regione riconciliati: {regional_totals}")


if __name__ == "__main__":
    main()
