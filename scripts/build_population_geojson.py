#!/usr/bin/env python3
"""Build regional population GeoJSON from ISTAT CSV and boundary data."""

from __future__ import annotations

import argparse
import csv
import io
import json
import math
import urllib.error
import urllib.request
import unicodedata
import zipfile
from pathlib import Path
from typing import Any

import shapefile
from pyproj import Transformer


ROOT = Path(__file__).resolve().parents[1]
DEFAULT_CSV = ROOT / "data/raw/file_POSAS_2026_it_Regioni.csv"
DEFAULT_BOUNDARIES = ROOT / "data/source/Limiti01012026_g.zip"
DEFAULT_OUTPUT = ROOT / "web/data/it-pop-2026.geojson"
BOUNDARY_URL = (
    "https://www.istat.it/storage/cartografia/confini_amministrativi/"
    "generalizzati/2026/Limiti01012026_g.zip"
)
BOUNDARY_STEM = "Reg01012026_g/Reg01012026_g_WGS84"
AGE_CODES = set(range(101))
TOTAL_AGE_CODE = 999


def _normalized_name(name: str) -> str:
    return unicodedata.normalize("NFC", name.strip()).casefold()


def validate_region(region: dict[str, Any]) -> None:
    ages: dict[int, tuple[int, int, int]] = region["ages"]
    missing_ages = AGE_CODES - ages.keys()
    extra_ages = ages.keys() - AGE_CODES
    if missing_ages or extra_ages:
        raise ValueError(
            f"{region['name']}: classi d'età mancanti o inattese "
            f"(mancanti: {sorted(missing_ages)}, inattese: {sorted(extra_ages)})"
        )

    total = region["total"]
    if total is None:
        raise ValueError(f"{region['name']}: riga totale (codice età 999) mancante")
    summed_ages = tuple(sum(row[index] for row in ages.values()) for index in range(3))
    if summed_ages != total:
        raise ValueError(
            f"{region['name']}: le classi d'età sommano a {summed_ages}, "
            f"ma il totale 999 è {total}"
        )


def load_population_csv(path: Path) -> dict[int, dict[str, Any]]:
    regions: dict[int, dict[str, Any]] = {}
    with path.open(encoding="utf-8-sig", newline="") as source:
        reader = csv.reader(source, delimiter=";")
        for line_number, row in enumerate(reader, start=1):
            if not row:
                continue
            if row[0].strip().casefold() == "codice regione":
                headers = [value.strip() for value in row]
                break
        else:
            raise ValueError(f"{path}: intestazione 'Codice regione' non trovata")

        required = [
            "Codice regione",
            "Regione",
            "Età",
            "Totale maschi",
            "Totale femmine",
            "Totale",
        ]
        if headers != required:
            raise ValueError(f"{path}: intestazioni inattese: {headers}")

        for line_number, row in enumerate(reader, start=line_number + 1):
            if not row:
                continue
            if len(row) == 1 and row[0].strip().casefold().startswith("nota:"):
                continue
            if len(row) != len(required):
                raise ValueError(f"{path}:{line_number}: attese 6 colonne, trovate {len(row)}")
            try:
                code = int(row[0].strip())
                age = int(row[2].strip())
                males, females, total = (int(value.strip()) for value in row[3:6])
            except ValueError as error:
                raise ValueError(f"{path}:{line_number}: valore numerico non valido") from error
            name = row[1].strip()
            if not name or min(males, females, total) < 0:
                raise ValueError(f"{path}:{line_number}: nome vuoto o conteggio negativo")
            if males + females != total:
                raise ValueError(
                    f"{path}:{line_number}: maschi + femmine non coincide col totale"
                )

            region = regions.setdefault(code, {"name": name, "ages": {}, "total": None})
            if region["name"] != name:
                raise ValueError(f"{path}:{line_number}: nomi diversi per il codice {code}")
            if age == TOTAL_AGE_CODE:
                if region["total"] is not None:
                    raise ValueError(f"{path}:{line_number}: totale duplicato per {name}")
                region["total"] = (males, females, total)
            else:
                if age not in AGE_CODES:
                    raise ValueError(f"{path}:{line_number}: codice età inatteso {age}")
                if age in region["ages"]:
                    raise ValueError(f"{path}:{line_number}: età {age} duplicata per {name}")
                region["ages"][age] = (males, females, total)

    if not regions:
        raise ValueError(f"{path}: nessun dato regionale trovato")
    names = [_normalized_name(region["name"]) for region in regions.values()]
    if len(names) != len(set(names)):
        raise ValueError(f"{path}: nomi di regione duplicati")
    for region in regions.values():
        validate_region(region)
    return regions


def download_boundaries(path: Path) -> Path:
    if path.exists():
        return path
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with urllib.request.urlopen(BOUNDARY_URL, timeout=90) as response:
            archive_data = response.read()
    except urllib.error.URLError as error:
        raise RuntimeError(f"download dei confini ISTAT non riuscito: {error}") from error
    try:
        with zipfile.ZipFile(io.BytesIO(archive_data)) as archive:
            archive.getinfo(f"{BOUNDARY_STEM}.shp")
            archive.getinfo(f"{BOUNDARY_STEM}.shx")
            archive.getinfo(f"{BOUNDARY_STEM}.dbf")
    except (zipfile.BadZipFile, KeyError) as error:
        raise ValueError("l'archivio scaricato non contiene il layer regionale ISTAT atteso") from error
    path.write_bytes(archive_data)
    return path


def _transform_coordinates(value: Any, transformer: Transformer) -> Any:
    if isinstance(value, (list, tuple)):
        if len(value) >= 2 and isinstance(value[0], (int, float)) and isinstance(value[1], (int, float)):
            longitude, latitude = transformer.transform(value[0], value[1])
            if not math.isfinite(longitude) or not math.isfinite(latitude):
                raise ValueError("coordinate non valide dopo la trasformazione in WGS84")
            return [longitude, latitude, *value[2:]]
        if value:
            return [_transform_coordinates(item, transformer) for item in value]
    raise ValueError("geometria shapefile con coordinate in formato inatteso")


def build_feature_collection(
    regions: dict[int, dict[str, Any]], boundary_zip: Path
) -> dict[str, Any]:
    transformer = Transformer.from_crs("EPSG:32632", "EPSG:4326", always_xy=True)
    features: list[dict[str, Any]] = []
    boundary_codes: set[int] = set()

    with zipfile.ZipFile(boundary_zip) as archive:
        projection = archive.read(f"{BOUNDARY_STEM}.prj").decode("utf-8")
        if "WGS_1984_UTM_Zone_32N" not in projection:
            raise ValueError("proiezione dei confini ISTAT diversa da EPSG:32632")
        reader = shapefile.Reader(
            shp=io.BytesIO(archive.read(f"{BOUNDARY_STEM}.shp")),
            shx=io.BytesIO(archive.read(f"{BOUNDARY_STEM}.shx")),
            dbf=io.BytesIO(archive.read(f"{BOUNDARY_STEM}.dbf")),
            encoding="utf-8",
        )
        field_names = [field[0] for field in reader.fields[1:]]
        required_fields = {"COD_REG", "DEN_REG", "Shape_Area"}
        if not required_fields.issubset(field_names):
            raise ValueError(f"campi mancanti nello shapefile ISTAT: {required_fields - set(field_names)}")

        for shape_record in reader.iterShapeRecords():
            record = dict(zip(field_names, shape_record.record))
            code = int(record["COD_REG"])
            if code in boundary_codes:
                raise ValueError(f"codice regionale duplicato nei confini ISTAT: {code}")
            boundary_codes.add(code)
            if code not in regions:
                raise ValueError(f"regione ISTAT senza dati nel CSV: codice {code}")
            region = regions[code]
            if _normalized_name(record["DEN_REG"]) != _normalized_name(region["name"]):
                raise ValueError(
                    f"nome regione non corrispondente per codice {code}: "
                    f"{record['DEN_REG']!r} / {region['name']!r}"
                )

            males, females, population = region["total"]
            under_15 = sum(region["ages"][age][2] for age in range(15))
            over_64 = sum(region["ages"][age][2] for age in range(65, 101))
            area_km2 = float(record["Shape_Area"]) / 1_000_000
            if area_km2 <= 0:
                raise ValueError(f"superficie non valida per {region['name']}")

            properties = {
                "codice_regione": f"{code:02d}",
                "regione": region["name"],
                "popolazione": population,
                "maschi": males,
                "femmine": females,
                "under_15": under_15,
                "over_64": over_64,
                "percentuale_over_64": round(over_64 / population * 100, 2),
                "area_km2": round(area_km2, 2),
                "densita_ab_km2": round(population / area_km2, 2),
            }
            raw_geometry = shape_record.shape.__geo_interface__
            geometry = {
                "type": raw_geometry["type"],
                "coordinates": _transform_coordinates(raw_geometry["coordinates"], transformer),
            }
            features.append({"type": "Feature", "geometry": geometry, "properties": properties})

        reader.close()

    missing_codes = regions.keys() - boundary_codes
    if missing_codes:
        raise ValueError(f"regioni presenti nel CSV ma assenti dai confini: {sorted(missing_codes)}")
    if len(features) != len(regions):
        raise ValueError(f"attese {len(regions)} regioni, generate {len(features)} geometrie")

    features.sort(key=lambda feature: feature["properties"]["regione"])
    return {
        "type": "FeatureCollection",
        "name": "Popolazione residente per regione — Italia, 2026",
        "metadata": {
            "riferimento": "1 gennaio 2026",
            "popolazione_fonte": "ISTAT, popolazione residente per età e sesso (stima)",
            "confini_fonte": "ISTAT, confini amministrativi generalizzati al 1 gennaio 2026",
            "crs": "EPSG:4326",
        },
        "features": features,
    }


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--csv", type=Path, default=DEFAULT_CSV, help="CSV ISTAT di input")
    parser.add_argument(
        "--boundaries",
        type=Path,
        default=DEFAULT_BOUNDARIES,
        help="archivio ZIP generalizzato ISTAT 2026 (scaricato automaticamente se assente)",
    )
    parser.add_argument("--output", type=Path, default=DEFAULT_OUTPUT, help="GeoJSON generato")
    args = parser.parse_args()

    try:
        regions = load_population_csv(args.csv)
        boundaries = download_boundaries(args.boundaries)
        collection = build_feature_collection(regions, boundaries)
        args.output.parent.mkdir(parents=True, exist_ok=True)
        args.output.write_text(
            json.dumps(collection, ensure_ascii=False, separators=(",", ":")) + "\n",
            encoding="utf-8",
        )
    except (OSError, ValueError, RuntimeError, zipfile.BadZipFile, shapefile.ShapefileException) as error:
        parser.error(str(error))

    national_total = sum(feature["properties"]["popolazione"] for feature in collection["features"])
    print(f"GeoJSON generato: {args.output} ({len(collection['features'])} regioni)")
    print(f"Popolazione totale: {national_total:,}".replace(",", "."))


if __name__ == "__main__":
    main()
