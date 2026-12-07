"""Build the browser search index from ISTAT municipal boundaries."""

from __future__ import annotations

import io
import json
import math
import zipfile
from pathlib import Path
from typing import Any

import shapefile
from pyproj import Transformer
from shapely import make_valid
from shapely.geometry import shape as shapely_shape

from scripts.core.io import atomic_write_json, sha256_file
from scripts.sources.istat import RAW_DIR


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_BOUNDARIES = RAW_DIR / "Limiti01012026_g.zip"
DEFAULT_OUTPUT = ROOT / "web/data/municipality-search.json"
BOUNDARY_STEM = "Com01012026_g/Com01012026_g_WGS84"
EXPECTED_MUNICIPALITIES = 7896
REQUIRED_FIELDS = {"PRO_COM_T", "COMUNE", "COD_REG"}
GEOGRAPHIC_TRANSFORMER = Transformer.from_crs(
    "EPSG:32632",
    "EPSG:4326",
    always_xy=True,
)


def _read_search_records(
    boundaries_archive: Path,
    *,
    expected_count: int,
) -> list[dict[str, Any]]:
    try:
        with zipfile.ZipFile(boundaries_archive) as archive:
            reader = shapefile.Reader(
                shp=io.BytesIO(archive.read(f"{BOUNDARY_STEM}.shp")),
                shx=io.BytesIO(archive.read(f"{BOUNDARY_STEM}.shx")),
                dbf=io.BytesIO(archive.read(f"{BOUNDARY_STEM}.dbf")),
                encoding="utf-8",
            )
    except KeyError as error:
        raise ValueError(f"{boundaries_archive}: layer comunale incompleto") from error
    except zipfile.BadZipFile as error:
        raise ValueError(f"{boundaries_archive}: archivio ZIP non valido") from error

    try:
        fields = [field[0] for field in reader.fields[1:]]
        if missing := REQUIRED_FIELDS - set(fields):
            raise ValueError(
                f"{boundaries_archive}: campi comunali mancanti {sorted(missing)}"
            )
        records: list[dict[str, Any]] = []
        seen_codes: set[str] = set()
        for line_number, item in enumerate(reader.iterShapeRecords(), start=1):
            record = dict(zip(fields, item.record))
            code = str(record["PRO_COM_T"]).strip().zfill(6)
            name = str(record["COMUNE"]).strip()
            try:
                region_code = int(record["COD_REG"])
                geometry = shapely_shape(item.shape.__geo_interface__)
            except (TypeError, ValueError) as error:
                raise ValueError(
                    f"{boundaries_archive}: record comunale {line_number} non valido"
                ) from error
            if (
                len(code) != 6
                or not code.isdigit()
                or not name
                or not 1 <= region_code <= 20
                or geometry.is_empty
            ):
                raise ValueError(
                    f"{boundaries_archive}: record comunale {line_number} non valido"
                )
            if code in seen_codes:
                raise ValueError(f"{boundaries_archive}: codice comunale duplicato {code}")
            seen_codes.add(code)
            if not geometry.is_valid:
                geometry = make_valid(geometry)
            point = geometry.representative_point()
            longitude, latitude = GEOGRAPHIC_TRANSFORMER.transform(point.x, point.y)
            if (
                not math.isfinite(longitude)
                or not math.isfinite(latitude)
                or not -180 <= longitude <= 180
                or not -90 <= latitude <= 90
                or not geometry.covers(point)
            ):
                raise ValueError(
                    f"{boundaries_archive}: punto rappresentativo non valido "
                    f"per il comune {code}"
                )
            records.append({
                "code": code,
                "name": name,
                "region_code": f"{region_code:02d}",
                "coordinates": [round(longitude, 6), round(latitude, 6)],
            })
    finally:
        reader.close()

    if len(records) != expected_count:
        raise ValueError(
            f"{boundaries_archive}: attesi {expected_count:,} comuni, "
            f"trovati {len(records):,}"
        )
    return sorted(records, key=lambda record: record["code"])


def build_municipality_search_index(
    boundaries_archive: Path = DEFAULT_BOUNDARIES,
    output: Path | None = DEFAULT_OUTPUT,
    *,
    expected_count: int = EXPECTED_MUNICIPALITIES,
) -> dict[str, Any]:
    if not boundaries_archive.is_file():
        raise FileNotFoundError(f"confini comunali mancanti: {boundaries_archive}")
    document = {
        "version": 1,
        "source": "istat_municipal_boundaries_2026",
        "vintage": "2026-01-01",
        "source_sha256": sha256_file(boundaries_archive),
        "location_method": "representative_point",
        "features": _read_search_records(
            boundaries_archive,
            expected_count=expected_count,
        ),
    }
    if output is not None:
        atomic_write_json(output, document)
    return document


def validate_municipality_search_index(
    index_path: Path = DEFAULT_OUTPUT,
    boundaries_archive: Path = DEFAULT_BOUNDARIES,
    *,
    expected_count: int = EXPECTED_MUNICIPALITIES,
) -> dict[str, Any]:
    try:
        document = json.loads(index_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"{index_path}: indice di ricerca non leggibile") from error
    expected = build_municipality_search_index(
        boundaries_archive,
        output=None,
        expected_count=expected_count,
    )
    if document != expected:
        raise ValueError(
            f"{index_path}: indice di ricerca non coerente con i confini ISTAT"
        )
    return document
