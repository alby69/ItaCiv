"""Access ESA WorldCover 2021 v200 tiles for Italian land-cover samples."""

from __future__ import annotations

import json
import math
import re
import urllib.error
import urllib.request
from collections import Counter
from contextlib import ExitStack
from datetime import datetime, timezone
from pathlib import Path
from types import TracebackType
from typing import Any

import numpy as np
import rasterio
from shapely.geometry import Point, shape
from shapely.geometry.base import BaseGeometry
from shapely.strtree import STRtree

from scripts.core.io import atomic_binary_writer, sha256_file
from scripts.sources import Source


ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = ROOT / "data/raw"
DEFAULT_GRID_PATH = RAW_DIR / "esa_worldcover_2020_grid.geojson"
GRID_URL = (
    "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v100/2020/"
    "esa_worldcover_2020_grid.geojson"
)
TILE_URL_ROOT = (
    "https://esa-worldcover.s3.eu-central-1.amazonaws.com/v200/2021/map"
)
TILE_PREFIX = "ESA_WorldCover_10m_2021_v200_"
TILE_PATTERN = re.compile(r"^[NS]\d{2}[EW]\d{3}$")

LAND_COVER_CLASSES = (
    (10, "copertura arborea"),
    (20, "arbusteti"),
    (30, "praterie"),
    (40, "coltivi"),
    (50, "aree costruite"),
    (60, "suolo nudo o vegetazione rada"),
    (70, "neve e ghiaccio"),
    (80, "acque permanenti"),
    (90, "zone umide erbacee"),
    (95, "mangrovieti"),
    (100, "muschi e licheni"),
)
VALID_CLASS_CODES = {code for code, _ in LAND_COVER_CLASSES}

ESA_WORLDCOVER = Source(
    id="esa_worldcover_2021_v200",
    title="ESA WorldCover 10 m 2021 v200",
    publisher="European Space Agency / VITO",
    homepage="https://esa-worldcover.org/en/data-access",
    filename=DEFAULT_GRID_PATH.name,
    url=GRID_URL,
    description=(
        "Mappa globale di copertura del suolo a 10 m, anno 2021, versione "
        "v200; i campioni italiani sono aggregati per esagono."
    ),
    used_for=("classe di copertura del suolo predominante campionata per esagono",),
    vintage="2021",
    license=(
        "Creative Commons Attribution 4.0 International (CC BY 4.0). "
        "Per le mappe pubblicate attribuire: © ESA WorldCover project 2021 / "
        "Contains modified Copernicus Sentinel data (2021) processed by ESA "
        "WorldCover consortium."
    ),
)


def _download(url: str, path: Path) -> None:
    request = urllib.request.Request(
        url,
        headers={"User-Agent": "ItaCiv data pipeline/1.0"},
    )
    try:
        with urllib.request.urlopen(request, timeout=120) as response:
            with atomic_binary_writer(path) as output:
                while chunk := response.read(1024 * 1024):
                    output.write(chunk)
    except urllib.error.URLError as error:
        raise RuntimeError(
            f"download ESA WorldCover non riuscito ({url}): {error}"
        ) from error


def _read_grid(
    grid_path: Path,
) -> tuple[list[str], list[BaseGeometry], STRtree]:
    try:
        grid = json.loads(grid_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise ValueError(f"{grid_path}: griglia ESA WorldCover non leggibile") from error
    features = grid.get("features") if isinstance(grid, dict) else None
    crs_name = (
        grid.get("crs", {}).get("properties", {}).get("name")
        if isinstance(grid, dict) and isinstance(grid.get("crs"), dict)
        else None
    )
    if (
        crs_name not in ("urn:ogc:def:crs:OGC:1.3:CRS84", "EPSG:4326")
        or not isinstance(features, list)
        or not features
    ):
        raise ValueError(f"{grid_path}: griglia ESA WorldCover non conforme")

    tiles: list[str] = []
    geometries: list[BaseGeometry] = []
    seen_tiles: set[str] = set()
    for feature in features:
        if not isinstance(feature, dict):
            raise ValueError(f"{grid_path}: feature tile WorldCover non valida")
        properties = feature.get("properties", {})
        tile = properties.get("ll_tile") if isinstance(properties, dict) else None
        geometry_data = feature.get("geometry")
        if (
            not isinstance(tile, str)
            or TILE_PATTERN.fullmatch(tile) is None
            or tile in seen_tiles
            or not isinstance(geometry_data, dict)
        ):
            raise ValueError(f"{grid_path}: feature tile WorldCover non valida")
        tile_geometry = shape(geometry_data)
        if tile_geometry.is_empty or not tile_geometry.is_valid:
            raise ValueError(f"{grid_path}: geometria tile WorldCover non valida")
        seen_tiles.add(tile)
        tiles.append(tile)
        geometries.append(tile_geometry)
    return tiles, geometries, STRtree(geometries)


def _grid_record(path: Path) -> dict[str, Any]:
    retrieved = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
    return {
        "file": str(path.relative_to(ROOT)),
        "url": GRID_URL,
        "retrieved": retrieved.isoformat(timespec="seconds").replace("+00:00", "Z"),
        "sha256": sha256_file(path),
        "bytes": path.stat().st_size,
    }


def fetch_esa_worldcover_grid(*, refresh: bool = False) -> dict[str, Any]:
    """Cache and validate ESA's tile index; map tiles are read as remote COGs."""
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    if refresh or not DEFAULT_GRID_PATH.is_file():
        _download(GRID_URL, DEFAULT_GRID_PATH)
    tiles, _, _ = _read_grid(DEFAULT_GRID_PATH)
    return {
        "source": ESA_WORLDCOVER,
        "file": _grid_record(DEFAULT_GRID_PATH),
        "tiles_in_grid": len(tiles),
    }


def worldcover_tile_url(tile: str) -> str:
    """Return the versioned public COG URL for a WorldCover tile."""
    if TILE_PATTERN.fullmatch(tile) is None:
        raise ValueError(f"identificativo tile WorldCover non valido: {tile!r}")
    return f"{TILE_URL_ROOT}/{TILE_PREFIX}{tile}_Map.tif"


def dominant_land_cover(values: list[int | None]) -> int:
    """Return the modal ESA class, breaking frequency ties by lower class code."""
    frequencies = Counter(value for value in values if value is not None)
    if not frequencies:
        return 0
    return min(frequencies, key=lambda value: (-frequencies[value], value))


def sample_land_cover_points(
    points: list[tuple[float, float]],
    grid_path: Path = DEFAULT_GRID_PATH,
) -> tuple[list[int | None], list[str]]:
    """Read ESA classes at WGS84 points through HTTP range requests to COG tiles."""
    if not points:
        return [], []
    with WorldCoverSampler(grid_path) as sampler:
        return sampler.sample(points)


class WorldCoverSampler:
    """Reuse tile indexes, open COGs, and GDAL block caches for a build."""

    def __init__(self, grid_path: Path = DEFAULT_GRID_PATH) -> None:
        self._tiles, self._geometries, self._tree = _read_grid(grid_path)
        self._stack = ExitStack()
        self._datasets: dict[str, rasterio.DatasetReader] = {}

    def __enter__(self) -> WorldCoverSampler:
        return self

    def __exit__(
        self,
        exc_type: type[BaseException] | None,
        exc_value: BaseException | None,
        traceback: TracebackType | None,
    ) -> bool | None:
        return self._stack.__exit__(exc_type, exc_value, traceback)

    def sample(
        self,
        points: list[tuple[float, float]],
    ) -> tuple[list[int | None], list[str]]:
        if not points:
            return [], []
        tile_points: dict[str, list[tuple[int, tuple[float, float]]]] = {}
        for index, (longitude, latitude) in enumerate(points):
            if (
                not math.isfinite(longitude)
                or not math.isfinite(latitude)
                or not -180 <= longitude <= 180
                or not -90 <= latitude <= 90
            ):
                raise ValueError("coordinate ESA WorldCover fuori intervallo")
            point = Point(longitude, latitude)
            matches = sorted(
                {
                    self._tiles[int(tile_index)]
                    for tile_index in self._tree.query(point)
                    if self._geometries[int(tile_index)].covers(point)
                }
            )
            for tile in matches:
                tile_points.setdefault(tile, []).append(
                    (index, (longitude, latitude))
                )

        results: list[int | None] = [None] * len(points)
        for tile in sorted(tile_points):
            dataset = self._dataset(tile)
            rows = tile_points[tile]
            try:
                samples = dataset.sample(
                    [point for _, point in rows],
                    masked=True,
                )
                for (index, _), sample in zip(rows, samples):
                    if results[index] is not None or np.ma.is_masked(sample[0]):
                        continue
                    value = int(sample[0])
                    if value == 0:
                        continue
                    if value not in VALID_CLASS_CODES:
                        raise ValueError(f"classe ESA WorldCover sconosciuta: {value}")
                    results[index] = value
            except rasterio.errors.RasterioError as error:
                raise RuntimeError(
                    f"lettura tile ESA WorldCover non riuscita ({tile}): {error}"
                ) from error
        return results, sorted(tile_points)

    def _dataset(self, tile: str) -> rasterio.DatasetReader:
        if tile not in self._datasets:
            url = worldcover_tile_url(tile)
            try:
                dataset = self._stack.enter_context(
                    rasterio.open(f"/vsicurl/{url}")
                )
            except rasterio.errors.RasterioError as error:
                raise RuntimeError(
                    f"lettura tile ESA WorldCover non riuscita ({tile}): {error}"
                ) from error
            if (
                dataset.count != 1
                or dataset.crs is None
                or dataset.crs.to_epsg() != 4326
                or dataset.dtypes[0] != "uint8"
            ):
                raise ValueError(f"tile ESA WorldCover non conforme: {tile}")
            self._datasets[tile] = dataset
        return self._datasets[tile]
