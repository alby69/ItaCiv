"""Export the odd-r world grid as browser-ready WGS84 GeoJSON."""

from __future__ import annotations

import json
import math
from pathlib import Path
from typing import Any

from pyproj import Transformer

from scripts.build.world import DEFAULT_WORLD, validate_world
from scripts.core.hexgrid import HexGrid
from scripts.core.io import atomic_write_bytes, sha256_file


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_OUTPUT = ROOT / "web/data/hexes.geojson"
WEB_CRS = "EPSG:4326"


def build_hex_collection(
    world: dict[str, Any],
    world_sha256: str,
) -> dict[str, Any]:
    validate_world(world)
    if len(world_sha256) != 64 or any(
        character not in "0123456789abcdef" for character in world_sha256
    ):
        raise ValueError("hash SHA-256 di world.json non valido")

    grid_data = world["grid"]
    grid = HexGrid(
        radius_km=grid_data["radius_km"],
        cols=grid_data["cols"],
        rows=grid_data["rows"],
    )
    origin = world["origin_m"]
    transformer = Transformer.from_crs(world["crs"], WEB_CRS, always_xy=True)
    features: list[dict[str, Any]] = []

    for cell_index, region_index in enumerate(world["owner_region"]):
        if region_index < 0:
            continue
        row, col = divmod(cell_index, grid.cols)
        vertices = grid.vertices_km(row, col)
        coordinates = [
            [
                round(longitude, 6),
                round(latitude, 6),
            ]
            for longitude, latitude in (
                transformer.transform(
                    origin["easting"] + x_km * 1000,
                    origin["northing"] - y_km * 1000,
                )
                for x_km, y_km in reversed(vertices)
            )
        ]
        if any(
            not math.isfinite(value)
            for coordinate in coordinates
            for value in coordinate
        ):
            raise ValueError(f"coordinate WGS84 non valida alla cella {cell_index}")
        coordinates.append(coordinates[0])
        features.append(
            {
                "type": "Feature",
                "id": cell_index,
                "geometry": {
                    "type": "Polygon",
                    "coordinates": [coordinates],
                },
                "properties": {"cell_index": cell_index},
            }
        )

    return {
        "type": "FeatureCollection",
        "world_sha256": world_sha256,
        "features": features,
    }


def validate_hex_collection(
    collection: dict[str, Any],
    world: dict[str, Any],
    world_sha256: str,
) -> None:
    if (
        not isinstance(collection, dict)
        or collection.get("type") != "FeatureCollection"
        or collection.get("world_sha256") != world_sha256
        or not isinstance(collection.get("features"), list)
    ):
        raise ValueError("hexes.geojson: FeatureCollection o hash non valido")

    expected_indices = [
        index
        for index, owner in enumerate(world["owner_region"])
        if owner >= 0
    ]
    features = collection["features"]
    if len(features) != len(expected_indices):
        raise ValueError("hexes.geojson: numero di celle italiane non valido")

    for feature, expected_index in zip(features, expected_indices):
        if not isinstance(feature, dict):
            raise ValueError(
                f"hexes.geojson: geometria non valida alla cella {expected_index}"
            )
        geometry = feature.get("geometry")
        coordinates = geometry.get("coordinates") if isinstance(geometry, dict) else None
        properties = feature.get("properties")
        if (
            feature.get("type") != "Feature"
            or type(feature.get("id")) is not int
            or feature["id"] != expected_index
            or not isinstance(geometry, dict)
            or geometry.get("type") != "Polygon"
            or not isinstance(properties, dict)
            or type(properties.get("cell_index")) is not int
            or properties["cell_index"] != expected_index
            or not isinstance(coordinates, list)
            or len(coordinates) != 1
            or not isinstance(coordinates[0], list)
            or len(coordinates[0]) != 7
            or coordinates[0][0] != coordinates[0][-1]
        ):
            raise ValueError(
                f"hexes.geojson: geometria non valida alla cella {expected_index}"
            )
        if any(
            not isinstance(position, list)
            or len(position) != 2
            or any(
                type(value) not in (int, float) or not math.isfinite(value)
                for value in position
            )
            or not -180 <= position[0] <= 180
            or not -90 <= position[1] <= 90
            for position in coordinates[0]
        ):
            raise ValueError(
                f"hexes.geojson: coordinate WGS84 non valide alla cella "
                f"{expected_index}"
            )


def build_hex_geojson(
    world_path: Path = DEFAULT_WORLD,
    output_path: Path = DEFAULT_OUTPUT,
) -> int:
    world = json.loads(world_path.read_text(encoding="utf-8"))
    world_sha256 = sha256_file(world_path)
    collection = build_hex_collection(world, world_sha256)
    validate_hex_collection(collection, world, world_sha256)
    content = json.dumps(
        collection,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8") + b"\n"
    atomic_write_bytes(output_path, content)
    return len(collection["features"])
