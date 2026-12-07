"""Shared readers and geographic bounds for Natural Earth web overlays."""

from __future__ import annotations

import math
import zipfile
from collections.abc import Iterator
from pathlib import Path
from typing import Any

from shapely.geometry import shape
from shapely.geometry.base import BaseGeometry

from scripts.build.world import _read_shapefile
from scripts.sources import Source


def read_layer(
    archive_path: Path,
    source: Source,
) -> Iterator[tuple[dict[str, Any], BaseGeometry]]:
    try:
        with zipfile.ZipFile(archive_path) as archive:
            members = sorted(
                member
                for member in archive.namelist()
                if member.lower().endswith(".shp")
            )
            if len(members) != 1:
                raise ValueError(
                    f"{source.id}: atteso un solo shapefile, trovati {len(members)}"
                )
            yield from _read_shapefile(archive, members[0][:-4])
    except zipfile.BadZipFile as error:
        raise ValueError(f"{archive_path}: archivio ZIP non valido") from error


def clip_bounds_from_geojson(
    collection: dict[str, Any],
    margin_degrees: float,
) -> tuple[float, float, float, float]:
    if (
        not isinstance(collection, dict)
        or collection.get("type") != "FeatureCollection"
        or not isinstance(collection.get("features"), list)
        or not collection["features"]
        or not math.isfinite(margin_degrees)
        or margin_degrees < 0
    ):
        raise ValueError("GeoJSON: FeatureCollection o margine non valido")
    bounds = [
        shape(feature["geometry"]).bounds
        for feature in collection["features"]
        if isinstance(feature, dict) and isinstance(feature.get("geometry"), dict)
    ]
    if len(bounds) != len(collection["features"]):
        raise ValueError("GeoJSON: geometria non valida")
    min_x = min(bound[0] for bound in bounds) - margin_degrees
    min_y = min(bound[1] for bound in bounds) - margin_degrees
    max_x = max(bound[2] for bound in bounds) + margin_degrees
    max_y = max(bound[3] for bound in bounds) + margin_degrees
    if (
        any(not math.isfinite(value) for value in (min_x, min_y, max_x, max_y))
        or min_x < -180
        or min_y < -90
        or max_x > 180
        or max_y > 90
    ):
        raise ValueError("GeoJSON: estensione geografica non valida")
    return min_x, min_y, max_x, max_y
