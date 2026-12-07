"""Build clipped Natural Earth road and rail overlays for the web map."""

from __future__ import annotations

import json
import math
from collections.abc import Iterable
from pathlib import Path
from typing import Any

from shapely import make_valid
from shapely.geometry import box, mapping, shape
from shapely.geometry.base import BaseGeometry

from scripts.build.hex_geojson import DEFAULT_OUTPUT as DEFAULT_HEX_GEOJSON
from scripts.build.natural_earth_overlay import (
    clip_bounds_from_geojson,
    read_layer,
)
from scripts.core.io import atomic_write_bytes, sha256_file
from scripts.sources.natural_earth import NATURAL_EARTH_TRANSPORT_SOURCES


ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = ROOT / "data/raw"
MANIFEST_PATH = RAW_DIR / "manifest.json"
DEFAULT_OUTPUT = ROOT / "web/data/transport.geojson"
CLIP_MARGIN_DEGREES = 0.75
TRANSPORT_SOURCE_IDS = tuple(
    source.id for source in NATURAL_EARTH_TRANSPORT_SOURCES
)
TRANSPORT_SOURCE_BY_ID = {
    source.id: source for source in NATURAL_EARTH_TRANSPORT_SOURCES
}
_ALLOWED_GEOMETRY_TYPES = {
    "road": {"LineString", "MultiLineString"},
    "rail": {"LineString", "MultiLineString"},
}
_ATTRIBUTION = "Natural Earth; dati di pubblico dominio."


def read_transport_source_files() -> list[dict[str, Any]]:
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    if manifest.get("version") != 1 or not isinstance(manifest.get("files"), list):
        raise ValueError(f"{MANIFEST_PATH}: formato manifest non valido")
    manifest_by_id = {
        record.get("source_id"): record
        for record in manifest["files"]
        if isinstance(record, dict)
    }

    source_files = []
    for source_id in TRANSPORT_SOURCE_IDS:
        record = manifest_by_id.get(source_id)
        if not isinstance(record, dict):
            raise ValueError(
                f"metadati mancanti per {source_id}: eseguire prima `pipeline fetch`"
            )
        source = TRANSPORT_SOURCE_BY_ID[source_id]
        expected_file = f"data/raw/{source.filename}"
        required = ("file", "url", "retrieved", "sha256", "bytes")
        if (
            any(not isinstance(record.get(key), str) for key in required[:-1])
            or record.get("file") != expected_file
            or record.get("url") != source.url
            or len(record["sha256"]) != 64
            or any(
                character not in "0123456789abcdef"
                for character in record["sha256"]
            )
        ):
            raise ValueError(f"metadati manifest non validi per {source_id}")
        file_size = record.get("bytes")
        if type(file_size) is not int or file_size <= 0:
            raise ValueError(f"dimensione manifest non valida per {source_id}")
        archive_path = ROOT / record["file"]
        if (
            not archive_path.is_file()
            or archive_path.stat().st_size != file_size
            or sha256_file(archive_path) != record["sha256"]
        ):
            raise ValueError(f"hash o dimensione discordante per {archive_path}")
        source_files.append(
            {
                "source_id": source_id,
                "file": record["file"],
                "url": record["url"],
                "retrieved": record["retrieved"],
                "sha256": record["sha256"],
                "bytes": file_size,
            }
        )
    return source_files


def build_transport_collection(
    clip_bounds: tuple[float, float, float, float],
    layer_records: Iterable[
        tuple[str, str, Iterable[tuple[dict[str, Any], BaseGeometry]]]
    ],
    hexes_sha256: str,
    source_files: list[dict[str, Any]],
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
        or clip_bounds[0] < -180
        or clip_bounds[1] < -90
        or clip_bounds[2] > 180
        or clip_bounds[3] > 90
    ):
        raise ValueError("limiti di ritaglio infrastrutturale non validi")
    if [
        item.get("source_id") for item in source_files if isinstance(item, dict)
    ] != list(TRANSPORT_SOURCE_IDS):
        raise ValueError("provenienza delle fonti stradali/ferroviarie non valida")

    clip = box(*clip_bounds)
    features: list[dict[str, Any]] = []
    seen_geometries: set[tuple[str, bytes]] = set()
    for source_id, kind, records in layer_records:
        if (
            source_id not in TRANSPORT_SOURCE_IDS
            or kind not in _ALLOWED_GEOMETRY_TYPES
        ):
            raise ValueError(f"fonte o tipo infrastrutturale non valido: {source_id}/{kind}")
        for record, geometry in records:
            feature_class = (
                record.get("featurecla")
                or record.get("type")
                or record.get("feature")
                or ""
            )
            if kind == "road" and str(feature_class).casefold() == "ferry":
                continue
            if geometry.is_empty:
                raise ValueError(f"{source_id}: geometria sorgente vuota")
            if not geometry.is_valid:
                geometry = make_valid(geometry)
                if geometry.is_empty or not geometry.is_valid:
                    raise ValueError(f"{source_id}: geometria sorgente non valida")
            min_x, min_y, max_x, max_y = geometry.bounds
            if (
                max_x < clip_bounds[0]
                or min_x > clip_bounds[2]
                or max_y < clip_bounds[1]
                or min_y > clip_bounds[3]
            ):
                continue
            if not geometry.intersects(clip):
                continue
            clipped = geometry.intersection(clip)
            if clipped.is_empty or clipped.geom_type not in _ALLOWED_GEOMETRY_TYPES[kind]:
                continue
            if not clipped.is_valid:
                clipped = make_valid(clipped)
                if clipped.is_empty or not clipped.is_valid:
                    raise ValueError(f"{source_id}: geometria ritagliata non valida")
                if clipped.geom_type not in _ALLOWED_GEOMETRY_TYPES[kind]:
                    continue

            key = (kind, clipped.normalize().wkb)
            if key in seen_geometries:
                continue
            seen_geometries.add(key)
            name = record.get("name") or record.get("name_en") or ""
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
    if not counts["road"] or not counts["rail"]:
        raise ValueError(
            "dati infrastrutturali vuoti dopo il ritaglio "
            f"(strade={counts['road']}, ferrovie={counts['rail']})"
        )
    return {
        "type": "FeatureCollection",
        "version": 1,
        "hexes_sha256": hexes_sha256,
        "clip_bounds": [round(value, 6) for value in clip_bounds],
        "sources": list(TRANSPORT_SOURCE_IDS),
        "source_files": source_files,
        "attribution": _ATTRIBUTION,
        "features": features,
    }


def validate_transport_collection(
    collection: dict[str, Any],
    hexes_sha256: str,
    expected_source_files: list[dict[str, Any]] | None = None,
) -> None:
    clip_bounds = (
        collection.get("clip_bounds") if isinstance(collection, dict) else None
    )
    source_files = (
        collection.get("source_files") if isinstance(collection, dict) else None
    )
    if (
        not isinstance(collection, dict)
        or collection.get("type") != "FeatureCollection"
        or collection.get("version") != 1
        or collection.get("hexes_sha256") != hexes_sha256
        or collection.get("sources") != list(TRANSPORT_SOURCE_IDS)
        or collection.get("attribution") != _ATTRIBUTION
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
        or not isinstance(source_files, list)
        or len(source_files) != len(TRANSPORT_SOURCE_IDS)
    ):
        raise ValueError("transport.geojson: struttura, fonti o hash non validi")
    if (
        expected_source_files is not None
        and source_files != expected_source_files
    ):
        raise ValueError("transport.geojson: provenienza fonte non aggiornata")

    for source_id, record in zip(TRANSPORT_SOURCE_IDS, source_files):
        source_hash = record.get("sha256") if isinstance(record, dict) else None
        if (
            not isinstance(record, dict)
            or record.get("source_id") != source_id
            or record.get("file")
            != f"data/raw/{TRANSPORT_SOURCE_BY_ID[source_id].filename}"
            or not isinstance(record.get("url"), str)
            or not isinstance(record.get("retrieved"), str)
            or not isinstance(source_hash, str)
            or len(source_hash) != 64
            or any(
                character not in "0123456789abcdef"
                for character in source_hash
            )
            or type(record.get("bytes")) is not int
            or record["bytes"] <= 0
        ):
            raise ValueError("transport.geojson: metadati di fonte non validi")

    counts = {"road": 0, "rail": 0}
    for feature_index, feature in enumerate(collection["features"]):
        if not isinstance(feature, dict):
            raise ValueError(
                f"transport.geojson: feature non valida all'indice {feature_index}"
            )
        properties = feature.get("properties")
        geometry_data = feature.get("geometry")
        if (
            feature.get("type") != "Feature"
            or type(feature.get("id")) is not int
            or feature["id"] != feature_index
            or not isinstance(properties, dict)
            or properties.get("kind") not in _ALLOWED_GEOMETRY_TYPES
            or properties.get("source_id") not in TRANSPORT_SOURCE_IDS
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
                f"transport.geojson: feature non valida all'indice {feature_index}"
            )
        geometry = shape(geometry_data)
        min_x, min_y, max_x, max_y = geometry.bounds
        if (
            geometry.is_empty
            or not geometry.is_valid
            or geometry.geom_type not in _ALLOWED_GEOMETRY_TYPES[properties["kind"]]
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
                f"transport.geojson: geometria non valida all'indice {feature_index}"
            )
        counts[properties["kind"]] += 1

    if not counts["road"] or not counts["rail"]:
        raise ValueError("transport.geojson: mancano strade o ferrovie")


def build_transport_geojson(
    hexes_path: Path = DEFAULT_HEX_GEOJSON,
    output_path: Path = DEFAULT_OUTPUT,
) -> dict[str, int]:
    hexes = json.loads(hexes_path.read_text(encoding="utf-8"))
    clip_bounds = clip_bounds_from_geojson(hexes, CLIP_MARGIN_DEGREES)
    source_files = read_transport_source_files()
    layer_records = [
        (
            source.id,
            "road" if source.id == TRANSPORT_SOURCE_IDS[0] else "rail",
            read_layer(RAW_DIR / source.filename, source),
        )
        for source in NATURAL_EARTH_TRANSPORT_SOURCES
    ]
    hexes_sha256 = sha256_file(hexes_path)
    collection = build_transport_collection(
        clip_bounds,
        layer_records,
        hexes_sha256,
        source_files,
    )
    validate_transport_collection(collection, hexes_sha256)
    content = json.dumps(
        collection,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8") + b"\n"
    atomic_write_bytes(output_path, content)
    return {
        "features": len(collection["features"]),
        "roads": sum(
            feature["properties"]["kind"] == "road"
            for feature in collection["features"]
        ),
        "rail": sum(
            feature["properties"]["kind"] == "rail"
            for feature in collection["features"]
        ),
        "bytes": len(content),
    }
