"""Regression checks for representative islands, coasts, lagoons, and mountains."""

from __future__ import annotations

import math
from dataclasses import dataclass
from typing import Any

from pyproj import Transformer

from scripts.core.hexgrid import HexGrid


@dataclass(frozen=True)
class GeographicLandmark:
    name: str
    longitude: float
    latitude: float
    kind: str
    region_code: str | None = None
    minimum_elevation_m: int | None = None
    expected_cover: int | None = None


GEOGRAPHIC_LANDMARKS = (
    GeographicLandmark("Sicilia", 14.0, 37.5, "island", "19"),
    GeographicLandmark("Sardegna", 9.0, 40.0, "island", "20"),
    GeographicLandmark("Elba", 10.3, 42.8, "island", "09"),
    GeographicLandmark("Pantelleria", 11.95, 36.8, "island", "19"),
    GeographicLandmark("Lampedusa", 12.6, 35.5, "island", "19"),
    GeographicLandmark("La Maddalena", 9.4, 41.2, "island", "20"),
    GeographicLandmark("Capri", 14.23, 40.55, "island", "15"),
    GeographicLandmark("Ischia", 13.95, 40.73, "island", "15"),
    GeographicLandmark("Ustica", 13.19, 38.71, "island", "19"),
    GeographicLandmark("Lipari", 14.96, 38.47, "island", "19"),
    GeographicLandmark("Stromboli", 15.21, 38.79, "island", "19"),
    GeographicLandmark("Favignana", 12.33, 37.93, "island", "19"),
    GeographicLandmark("San Pietro", 8.4, 39.15, "island", "20"),
    GeographicLandmark("Procida", 14.01, 40.76, "island", "15"),
    GeographicLandmark("Orbetello", 11.2, 42.4, "coast", "09"),
    GeographicLandmark("Laguna veneta", 12.3, 45.4, "lagoon", "05", expected_cover=80),
    GeographicLandmark("Aosta", 7.3, 45.7, "mountain", minimum_elevation_m=1000),
    GeographicLandmark("Monte Rosa", 7.87, 45.94, "mountain", minimum_elevation_m=1000),
    GeographicLandmark("Dolomiti", 12.1, 46.4, "mountain", minimum_elevation_m=1000),
    GeographicLandmark("Gran Sasso", 13.55, 42.47, "mountain", minimum_elevation_m=1000),
    GeographicLandmark("Etna", 15.0, 37.75, "mountain", minimum_elevation_m=1000),
)

_LANDMARK_KINDS = {"island", "coast", "lagoon", "mountain"}
_MAX_COAST_LAND_FRACTION = 0.75


def validate_geographic_landmarks(
    world: dict[str, Any],
    landmarks: tuple[GeographicLandmark, ...] = GEOGRAPHIC_LANDMARKS,
) -> dict[str, int]:
    grid_data = world["grid"]
    grid = HexGrid(
        radius_km=grid_data["radius_km"],
        cols=grid_data["cols"],
        rows=grid_data["rows"],
    )
    transformer = Transformer.from_crs(
        "EPSG:4326",
        world["crs"],
        always_xy=True,
    )
    origin = world["origin_m"]
    hex_area_km2 = 3 * math.sqrt(3) * grid.radius_km**2 / 2
    report = {kind: 0 for kind in _LANDMARK_KINDS}

    for landmark in landmarks:
        if (
            landmark.kind not in _LANDMARK_KINDS
            or not math.isfinite(landmark.longitude)
            or not math.isfinite(landmark.latitude)
            or not -180 <= landmark.longitude <= 180
            or not -90 <= landmark.latitude <= 90
        ):
            raise ValueError(f"QA geografico: punto di controllo non valido ({landmark.name})")
        easting, northing = transformer.transform(
            landmark.longitude,
            landmark.latitude,
        )
        cell_index = grid.point_to_cell(
            (easting - origin["easting"]) / 1000,
            (origin["northing"] - northing) / 1000,
        )
        if cell_index is None:
            raise ValueError(
                f"QA geografico: {landmark.name} fuori dalla griglia"
            )

        owner = world["owner_region"][cell_index]
        area = world["land_area_km2"][cell_index]
        if owner < 0 or area <= 0:
            raise ValueError(
                f"QA geografico: {landmark.name} non ricade in una cella italiana"
            )
        actual_region = world["regions"][owner]["code"]
        if landmark.region_code is not None and actual_region != landmark.region_code:
            raise ValueError(
                f"QA geografico: {landmark.name} assegnato alla regione "
                f"{actual_region}, attesa {landmark.region_code}"
            )
        if (
            landmark.kind == "coast"
            and area >= hex_area_km2 * _MAX_COAST_LAND_FRACTION
        ):
            raise ValueError(
                f"QA geografico: la costa di {landmark.name} non risulta parziale"
            )
        if (
            landmark.expected_cover is not None
            and world["cover"][cell_index] != landmark.expected_cover
        ):
            raise ValueError(
                f"QA geografico: copertura inattesa per {landmark.name}"
            )
        elevation = world["elevation_m"][cell_index]
        if (
            landmark.minimum_elevation_m is not None
            and (
                elevation is None
                or elevation < landmark.minimum_elevation_m
            )
        ):
            raise ValueError(
                f"QA geografico: quota insufficiente per {landmark.name}"
            )
        report[landmark.kind] += 1

    return report
