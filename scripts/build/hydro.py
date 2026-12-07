"""Build clipped Natural Earth lakes and rivers for the web map."""

from __future__ import annotations

import json
import math
import zipfile
from pathlib import Path
from typing import Any

from shapely import make_valid
from shapely.geometry import box, mapping, shape
from shapely.geometry.base import BaseGeometry

from scripts.build.hex_geojson import DEFAULT_OUTPUT as DEFAULT_HEX_GEOJSON
from scripts.build.world import _read_shapefile
from scripts.core.io import atomic_write_bytes, sha256_file
from scripts.sources import Source
from scripts.sources.natural_earth import (
    NATURAL_EARTH_LAKES,
    NATURAL_EARTH_LAKES_EUROPE,
    NATURAL_EARTH_RIVERS,
    NATURAL_EARTH_RIVERS_EUROPE,
)


ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = ROOT / "data/raw"
DEFAULT_OUTPUT = ROOT / "web/data/hydro.geojson"
CLIP_MARGIN_DEGREES = 0.75
LAKE_SOURCES = (NATURAL_EARTH_LAKES, NATURAL_EARTH_LAKES_EUROPE)
RIVER_SOURCES = (NATURAL_EARTH_RIVERS, NATURAL_EARTH_RIVERS_EUROPE)
HYDRO_SOURCE_IDS = tuple(
    source.id for source in (*LAKE_SOURCES, *RIVER_SOURCES)
)
_ALLOWED_GEOMETRY_TYPES = {
    "lake": {"Polygon", "MultiPolygon"},
    "river": {"LineString", "MultiLineString"},
}


def _read_layer(
    archive_path: Path,
    source: Source,
    kind: str,
) -> tuple[str, str, list[tuple[dict[str, Any], BaseGeometry]]]:
    try:
        with zipfile.ZipFile(archive_path) as archive:
            members = sorted(
                member
                for member in archive.namelist()
                if member.lower().endswith(".shp")
            )
            if len(members) != 1:
                raise ValueError(
                    f"{archive_path}: atteso un solo shapefile, trovati {len(members)}"
                )
            records = list(_read_shapefile(archive, members[0][:-4]))
    except zipfile.BadZipFile as error:
        raise ValueError(f"{archive_path}: archivio ZIP non valido") from error
    return source.id, kind, records


def _clip_bounds(hexes: dict[str, Any]) -> tuple[float, float, float, float]:
    if (
        not isinstance(hexes, dict)
        or hexes.get("type") != "FeatureCollection"
        or not isinstance(hexes.get("features"), list)
        or not hexes["features"]
    ):
        raise ValueError("hexes.geojson: FeatureCollection vuota o non valida")
    bounds = [
        shape(feature["geometry"]).bounds
        for feature in hexes["features"]
        if isinstance(feature, dict) and isinstance(feature.get("geometry"), dict)
    ]
    if len(bounds) != len(hexes["features"]):
        raise ValueError("hexes.geojson: geometria esagonale non valida")
    min_x = min(bound[0] for bound in bounds) - CLIP_MARGIN_DEGREES
    min_y = min(bound[1] for bound in bounds) - CLIP_MARGIN_DEGREES
    max_x = max(bound[2] for bound in bounds) + CLIP_MARGIN_DEGREES
    max_y = max(bound[3] for bound in bounds) + CLIP_MARGIN_DEGREES
    if any(not math.isfinite(value) for value in (min_x, min_y, max_x, max_y)):
        raise ValueError("hexes.geojson: estensione geografica non valida")
    return min_x, min_y, max_x, max_y


def build_hydro_collection(
    clip_bounds: tuple[float, float, float, float],
    layer_records: list[
        tuple[str, str, list[tuple[dict[str, Any], BaseGeometry]]]
    ],
    hexes_sha256: str,
) -> dict[str, Any]:
    if len(hexes_sha256) != 64 or any(
        character not in "0123456789abcdef" for character in hexes_sha256
    ):
        raise ValueError("hash SHA-256 di hexes.geojson non valido")
    if (
        len(clip_bounds) != 4
        or any(not math.isfinite(value) for value in clip_bounds)
        or clip_bounds[0] >= clip_bounds[2]
        or clip_bounds[1] >= clip_bounds[3]
    ):
        raise ValueError("limiti di ritaglio idrografico non validi")

    clip = box(*clip_bounds)
    features: list[dict[str, Any]] = []
    seen_geometries: set[tuple[str, bytes]] = set()
    for source_id, kind, records in layer_records:
        if source_id not in HYDRO_SOURCE_IDS or kind not in _ALLOWED_GEOMETRY_TYPES:
            raise ValueError(f"fonte o tipo idrografico non valido: {source_id}/{kind}")
        allowed_types = _ALLOWED_GEOMETRY_TYPES[kind]
        for record, geometry in records:
            if geometry.is_empty:
                raise ValueError(f"{source_id}: geometria sorgente vuota")
            if not geometry.is_valid:
                geometry = make_valid(geometry)
                if geometry.is_empty or not geometry.is_valid:
                    raise ValueError(f"{source_id}: geometria sorgente non valida")
            if not geometry.intersects(clip):
                continue
            clipped = geometry.intersection(clip)
            if clipped.is_empty or clipped.geom_type not in allowed_types:
                continue
            if not clipped.is_valid:
                clipped = make_valid(clipped)
                if clipped.is_empty or not clipped.is_valid:
                    raise ValueError(f"{source_id}: geometria ritagliata non valida")
                if clipped.geom_type not in allowed_types:
                    continue
            normalized_wkb = clipped.normalize().wkb
            key = (kind, normalized_wkb)
            if key in seen_geometries:
                continue
            seen_geometries.add(key)

            name = record.get("name") or record.get("name_en") or ""
            feature_class = record.get("featurecla") or ""
            scale_rank = record.get("scalerank")
            if type(scale_rank) not in (int, float) or not math.isfinite(scale_rank):
                scale_rank = None
            features.append(
                {
                    "type": "Feature",
                    "id": len(features),
                    "geometry": mapping(clipped),
                    "properties": {
                        "kind": kind,
                        "source_id": source_id,
                        "name": str(name).strip(),
                        "feature_class": str(feature_class).strip(),
                        "scale_rank": scale_rank,
                    },
                }
            )

    counts = {
        kind: sum(
            feature["properties"]["kind"] == kind for feature in features
        )
        for kind in _ALLOWED_GEOMETRY_TYPES
    }
    if not counts["lake"] or not counts["river"]:
        raise ValueError(
            "dati idrografici vuoti dopo il ritaglio "
            f"(laghi={counts['lake']}, fiumi={counts['river']})"
        )
    return {
        "type": "FeatureCollection",
        "version": 1,
        "hexes_sha256": hexes_sha256,
        "clip_bounds": [round(value, 6) for value in clip_bounds],
        "sources": list(HYDRO_SOURCE_IDS),
        "features": features,
    }


def validate_hydro_collection(
    collection: dict[str, Any],
    hexes_sha256: str,
) -> None:
    clip_bounds = (
        collection.get("clip_bounds") if isinstance(collection, dict) else None
    )
    if (
        not isinstance(collection, dict)
        or collection.get("type") != "FeatureCollection"
        or collection.get("version") != 1
        or collection.get("hexes_sha256") != hexes_sha256
        or collection.get("sources") != list(HYDRO_SOURCE_IDS)
        or not isinstance(collection.get("features"), list)
        or not isinstance(clip_bounds, list)
        or len(clip_bounds) != 4
        or any(
            type(value) not in (int, float) or not math.isfinite(value)
            for value in clip_bounds
        )
        or clip_bounds[0] < -180
        or clip_bounds[1] < -90
        or clip_bounds[2] > 180
        or clip_bounds[3] > 90
        or clip_bounds[0] >= clip_bounds[2]
        or clip_bounds[1] >= clip_bounds[3]
    ):
        raise ValueError("hydro.geojson: struttura, fonti o hash non validi")

    counts = {"lake": 0, "river": 0}
    for feature_index, feature in enumerate(collection["features"]):
        if not isinstance(feature, dict):
            raise ValueError(
                f"hydro.geojson: feature non valida all'indice {feature_index}"
            )
        properties = feature.get("properties")
        geometry_data = feature.get("geometry")
        if (
            feature.get("type") != "Feature"
            or type(feature.get("id")) is not int
            or feature["id"] != feature_index
            or not isinstance(properties, dict)
            or properties.get("kind") not in _ALLOWED_GEOMETRY_TYPES
            or properties.get("source_id") not in HYDRO_SOURCE_IDS
            or not isinstance(properties.get("name"), str)
            or not isinstance(properties.get("feature_class"), str)
            or (
                properties.get("scale_rank") is not None
                and (
                    type(properties["scale_rank"]) not in (int, float)
                    or not math.isfinite(properties["scale_rank"])
                )
            )
            or not isinstance(geometry_data, dict)
        ):
            raise ValueError(
                f"hydro.geojson: feature non valida all'indice {feature_index}"
            )
        geometry = shape(geometry_data)
        kind = properties["kind"]
        min_x, min_y, max_x, max_y = geometry.bounds
        if (
            geometry.is_empty
            or not geometry.is_valid
            or geometry.geom_type not in _ALLOWED_GEOMETRY_TYPES[kind]
            or min_x < clip_bounds[0] - 1e-8
            or min_y < clip_bounds[1] - 1e-8
            or max_x > clip_bounds[2] + 1e-8
            or max_y > clip_bounds[3] + 1e-8
            or min_x < -180
            or min_y < -90
            or max_x > 180
            or max_y > 90
        ):
            raise ValueError(
                f"hydro.geojson: geometria non valida all'indice {feature_index}"
            )
        counts[kind] += 1

    if not counts["lake"] or not counts["river"]:
        raise ValueError("hydro.geojson: mancano laghi o fiumi")


def build_hydro_geojson(
    hexes_path: Path = DEFAULT_HEX_GEOJSON,
    output_path: Path = DEFAULT_OUTPUT,
) -> dict[str, int]:
    hexes = json.loads(hexes_path.read_text(encoding="utf-8"))
    clip_bounds = _clip_bounds(hexes)
    layer_records = [
        _read_layer(RAW_DIR / source.filename, source, kind)
        for sources, kind in (
            (LAKE_SOURCES, "lake"),
            (RIVER_SOURCES, "river"),
        )
        for source in sources
    ]
    hexes_sha256 = sha256_file(hexes_path)
    collection = build_hydro_collection(
        clip_bounds,
        layer_records,
        hexes_sha256,
    )
    validate_hydro_collection(collection, hexes_sha256)
    content = json.dumps(
        collection,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8") + b"\n"
    atomic_write_bytes(output_path, content)
    return {
        "features": len(collection["features"]),
        "lakes": sum(
            feature["properties"]["kind"] == "lake"
            for feature in collection["features"]
        ),
        "rivers": sum(
            feature["properties"]["kind"] == "river"
            for feature in collection["features"]
        ),
        "bytes": len(content),
    }
