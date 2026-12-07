"""Download and validate the official ISTAT 2021 1 km population grid."""

from __future__ import annotations

import gzip
import io
import json
import re
import urllib.error
import urllib.parse
import urllib.request
from datetime import datetime, timezone
from pathlib import Path
from typing import Any, Iterator

from scripts.core.io import atomic_binary_writer, sha256_file
from scripts.sources import Source


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_GRID = ROOT / "data/raw/istat_population_grid_2021.jsonl.gz"
QUERY_URL = (
    "https://geoportale.istat.it/server/rest/services/Griglia/"
    "GrigliaCensPop2021_1kmq_Ind/MapServer/3/query"
)
RESULT_RECORD_COUNT = 2000
EXPECTED_RECORDS = 171_298
EXPECTED_POPULATION = 58_583_810
EXPECTED_AGE_65_PLUS = 13_945_869
GRID_ID_PATTERN = re.compile(r"^CRS3035RES1000mN(\d+)E(\d+)$")

ISTAT_POPULATION_GRID = Source(
    id="istat_population_grid_2021",
    title="Popolazione legale 2021 su griglia regolare da 1 km²",
    publisher="ISTAT",
    homepage="https://www.istat.it/notizia/statistiche-sulla-popolazione-per-griglia-regolare/",
    filename=DEFAULT_GRID.name,
    url=QUERY_URL,
    description=(
        "Censimento permanente 2021 su griglia regolare. La popolazione totale "
        "e i residenti di 65 anni e oltre sono usati esclusivamente come pesi "
        "spaziali, non come conteggi 2026."
    ),
    used_for=("pesi spaziali calibrati per le lenti esagonali 2026",),
    vintage="2021",
    license=(
        "Il layer non dichiara una licenza specifica; le note legali generali "
        "ISTAT indicano CC BY 4.0 salvo diversa indicazione. Verificare "
        "l'applicabilità al layer prima della redistribuzione: "
        "https://www.istat.it/note-legali/"
    ),
)


def parse_grid_id(value: str) -> tuple[int, int]:
    """Return the lower-left easting and northing of a 1 km EPSG:3035 cell."""
    match = GRID_ID_PATTERN.fullmatch(value)
    if match is None:
        raise ValueError(f"GRD_ID ISTAT non valido: {value!r}")
    northing, easting = (int(part) for part in match.groups())
    return easting, northing


def _validate_record(attributes: dict[str, Any]) -> dict[str, Any]:
    grid_id = attributes.get("GRD_ID")
    if not isinstance(grid_id, str):
        raise ValueError("record griglia ISTAT senza GRD_ID")
    parse_grid_id(grid_id)
    population = attributes.get("TOT_P_2021")
    age_65_plus = attributes.get("Y_GE65")
    if (
        type(population) is not int
        or population < 0
        or type(age_65_plus) is not int
        or age_65_plus < 0
        or (population == 0 and age_65_plus == 0)
    ):
        raise ValueError(f"{grid_id}: pesi ISTAT 2021 non validi")
    return {
        "grid_id": grid_id,
        "population_2021": population,
        "age_65_plus_2021": age_65_plus,
    }


def iter_population_grid(path: Path = DEFAULT_GRID) -> Iterator[dict[str, Any]]:
    """Stream validated positive-population grid records from the local cache."""
    try:
        with gzip.open(path, "rt", encoding="utf-8") as source:
            for line_number, line in enumerate(source, start=1):
                try:
                    value = json.loads(line)
                except json.JSONDecodeError as error:
                    raise ValueError(
                        f"{path}:{line_number}: JSON della griglia non valido"
                    ) from error
                if not isinstance(value, dict):
                    raise ValueError(f"{path}:{line_number}: record non valido")
                yield _validate_record(
                    {
                        "GRD_ID": value.get("grid_id"),
                        "TOT_P_2021": value.get("population_2021"),
                        "Y_GE65": value.get("age_65_plus_2021"),
                    }
                )
    except (OSError, EOFError) as error:
        raise ValueError(f"{path}: cache della griglia ISTAT non leggibile") from error


def validate_population_grid(path: Path = DEFAULT_GRID) -> dict[str, int]:
    """Validate cached record count and official 2021 totals."""
    count = 0
    population_total = 0
    age_65_plus_total = 0
    previous_grid_id = ""
    for record in iter_population_grid(path):
        grid_id = record["grid_id"]
        if grid_id <= previous_grid_id:
            raise ValueError(f"{path}: GRD_ID duplicato o ordine non deterministico")
        previous_grid_id = grid_id
        count += 1
        population_total += record["population_2021"]
        age_65_plus_total += record["age_65_plus_2021"]
    if (
        count != EXPECTED_RECORDS
        or population_total != EXPECTED_POPULATION
        or age_65_plus_total != EXPECTED_AGE_65_PLUS
    ):
        raise ValueError(
            f"{path}: totali griglia ISTAT inattesi "
            f"({count} celle, {population_total} residenti, "
            f"{age_65_plus_total} residenti 65+)"
        )
    return {
        "records": count,
        "population_2021": population_total,
        "age_65_plus_2021": age_65_plus_total,
    }


def _request_page(offset: int) -> dict[str, Any]:
    parameters = urllib.parse.urlencode(
        {
            "where": "CNTR_ID = 'IT' AND (TOT_P_2021 > 0 OR Y_GE65 > 0)",
            "outFields": "GRD_ID,TOT_P_2021,Y_GE65",
            "returnGeometry": "false",
            "orderByFields": "GRD_ID ASC",
            "resultOffset": str(offset),
            "resultRecordCount": str(RESULT_RECORD_COUNT),
            "f": "json",
        }
    )
    request = urllib.request.Request(
        f"{QUERY_URL}?{parameters}",
        headers={"User-Agent": "ItaCiv data pipeline/1.0"},
    )
    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            result = json.loads(response.read())
    except urllib.error.URLError as error:
        raise RuntimeError(
            f"download griglia ISTAT 2021 non riuscito: {error}"
        ) from error
    except json.JSONDecodeError as error:
        raise ValueError("risposta ArcGIS ISTAT non è JSON valido") from error
    if not isinstance(result, dict):
        raise ValueError("risposta ArcGIS ISTAT inattesa")
    if "error" in result:
        raise ValueError(f"errore ArcGIS ISTAT: {result['error']}")
    return result


def _write_grid(path: Path) -> None:
    count = 0
    population_total = 0
    age_65_plus_total = 0
    previous_grid_id = ""
    offset = 0
    with atomic_binary_writer(path) as raw:
        with gzip.GzipFile(fileobj=raw, mode="wb", filename="", mtime=0) as compressed:
            text = io.TextIOWrapper(compressed, encoding="utf-8", newline="")
            try:
                while True:
                    page = _request_page(offset)
                    features = page.get("features")
                    if not isinstance(features, list):
                        raise ValueError("risposta ArcGIS ISTAT senza features")
                    if not features:
                        if page.get("exceededTransferLimit"):
                            raise ValueError("paginazione ArcGIS ISTAT interrotta")
                        break
                    for feature in features:
                        if not isinstance(feature, dict) or not isinstance(
                            feature.get("attributes"), dict
                        ):
                            raise ValueError("feature ArcGIS ISTAT non valida")
                        record = _validate_record(feature["attributes"])
                        grid_id = record["grid_id"]
                        if grid_id <= previous_grid_id:
                            raise ValueError(
                                "ArcGIS ISTAT ha restituito GRD_ID duplicato "
                                "o fuori ordine"
                            )
                        previous_grid_id = grid_id
                        count += 1
                        population_total += record["population_2021"]
                        age_65_plus_total += record["age_65_plus_2021"]
                        text.write(
                            json.dumps(
                                record,
                                ensure_ascii=True,
                                separators=(",", ":"),
                                allow_nan=False,
                            )
                            + "\n"
                        )
                    offset += len(features)
                    if not page.get("exceededTransferLimit", False):
                        break
                if (
                    count != EXPECTED_RECORDS
                    or population_total != EXPECTED_POPULATION
                    or age_65_plus_total != EXPECTED_AGE_65_PLUS
                ):
                    raise ValueError(
                        "totali della griglia ISTAT 2021 inattesi "
                        f"({count} celle, {population_total} residenti, "
                        f"{age_65_plus_total} residenti 65+)"
                    )
                text.flush()
            finally:
                text.detach()


def fetch_population_grid(
    *,
    refresh: bool = False,
    path: Path = DEFAULT_GRID,
) -> dict[str, Any]:
    """Download, cache, verify, and return source-file provenance."""
    if refresh or not path.is_file():
        _write_grid(path)
    summary = validate_population_grid(path)
    retrieved = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
    return {
        "file": str(path.relative_to(ROOT)),
        "url": QUERY_URL,
        "retrieved": retrieved.isoformat(timespec="seconds").replace("+00:00", "Z"),
        "sha256": sha256_file(path),
        "bytes": path.stat().st_size,
        "summary": summary,
    }
