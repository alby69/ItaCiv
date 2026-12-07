"""Fetch and sample Copernicus GLO-90 elevation tiles."""

from __future__ import annotations

import math
import re
import urllib.error
import urllib.request
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

import numpy as np
import rasterio

from scripts.core.io import atomic_binary_writer, sha256_file
from scripts.sources import Source


ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = ROOT / "data/raw"
DEFAULT_TILE_DIR = RAW_DIR / "copernicus_dem_glo90"
TILE_LIST_PATH = RAW_DIR / "copernicus_dem_glo90_tileList.txt"
TILE_LIST_URL = "https://copernicus-dem-90m.s3.amazonaws.com/tileList.txt"
TILE_URL_ROOT = "https://copernicus-dem-90m.s3.amazonaws.com"
ITALY_BOUNDS = (6.0, 35.0, 19.0, 48.0)
TILE_PATTERN = re.compile(
    r"^Copernicus_DSM_COG_30_([NS])(\d{2})_00_([EW])(\d{3})_00_DEM$"
)

COPERNICUS_DEM_GLO90 = Source(
    id="copernicus_dem_glo90",
    title="Copernicus Digital Elevation Model GLO-90",
    publisher="Copernicus",
    homepage="https://registry.opendata.aws/copernicus-dem/",
    filename="copernicus_dem_glo90",
    url=TILE_URL_ROOT,
    description=(
        "Modello digitale di superficie Copernicus GLO-90, release 2021, "
        "campionato sui punti terrestri degli esagoni italiani."
    ),
    used_for=("elevazione mediana campionata per cella esagonale italiana",),
    vintage="2021",
    license=(
        "Licenza Copernicus DEM per accesso pubblico; consultare i termini "
        "ufficiali e le indicazioni di citazione: "
        "https://dataspace.copernicus.eu/explore-data/data-collections/"
        "copernicus-contributing-missions/collections-description/COP-DEM"
    ),
)


def tile_name(latitude: float, longitude: float) -> str:
    """Return the Copernicus GLO-90 tile identifier for a lon/lat point."""
    if (
        not math.isfinite(latitude)
        or not math.isfinite(longitude)
        or not -90 <= latitude < 90
        or not -180 <= longitude < 180
    ):
        raise ValueError("coordinate fuori dall'intervallo geografico")
    latitude_degree = math.floor(latitude)
    longitude_degree = math.floor(longitude)
    north_south = "N" if latitude_degree >= 0 else "S"
    east_west = "E" if longitude_degree >= 0 else "W"
    return (
        f"Copernicus_DSM_COG_30_{north_south}{abs(latitude_degree):02d}_00_"
        f"{east_west}{abs(longitude_degree):03d}_00_DEM"
    )


def _tile_origin(name: str) -> tuple[int, int]:
    match = TILE_PATTERN.fullmatch(name)
    if match is None:
        raise ValueError(f"identificativo tile Copernicus non valido: {name!r}")
    lat_sign, lat_value, lon_sign, lon_value = match.groups()
    latitude = int(lat_value) * (1 if lat_sign == "N" else -1)
    longitude = int(lon_value) * (1 if lon_sign == "E" else -1)
    return latitude, longitude


def _tile_names(tile_list: str, bounds: tuple[float, float, float, float]) -> list[str]:
    min_lon, min_lat, max_lon, max_lat = bounds
    if not (
        all(math.isfinite(value) for value in bounds)
        and -180 <= min_lon < max_lon <= 180
        and -90 <= min_lat < max_lat <= 90
    ):
        raise ValueError("bbox Copernicus DEM non valida")
    selected = []
    for line in tile_list.splitlines():
        name = line.strip()
        if not TILE_PATTERN.fullmatch(name):
            continue
        latitude, longitude = _tile_origin(name)
        if (
            math.floor(min_lat) <= latitude < math.ceil(max_lat)
            and math.floor(min_lon) <= longitude < math.ceil(max_lon)
        ):
            selected.append(name)
    return sorted(set(selected))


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
        raise RuntimeError(f"download Copernicus DEM non riuscito ({url}): {error}") from error


def _validate_tile(path: Path) -> None:
    try:
        with rasterio.open(path) as dataset:
            if (
                dataset.count != 1
                or dataset.crs is None
                or dataset.crs.to_epsg() != 4326
                or dataset.width <= 0
                or dataset.height <= 0
            ):
                raise ValueError(f"{path}: tile Copernicus DEM non conforme")
    except rasterio.errors.RasterioError as error:
        raise ValueError(f"{path}: GeoTIFF Copernicus DEM non leggibile") from error


def _file_record(path: Path, url: str) -> dict[str, Any]:
    retrieved = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
    return {
        "file": str(path.relative_to(ROOT)),
        "url": url,
        "retrieved": retrieved.isoformat(timespec="seconds").replace("+00:00", "Z"),
        "sha256": sha256_file(path),
        "bytes": path.stat().st_size,
    }


def fetch_copernicus_dem(
    *,
    refresh: bool = False,
    bounds: tuple[float, float, float, float] = ITALY_BOUNDS,
    tile_dir: Path = DEFAULT_TILE_DIR,
) -> dict[str, Any]:
    """Cache GLO-90 tiles covering the supplied geographic bounds."""
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    if refresh or not TILE_LIST_PATH.is_file():
        _download(TILE_LIST_URL, TILE_LIST_PATH)
    tile_list = TILE_LIST_PATH.read_text(encoding="utf-8")
    names = _tile_names(tile_list, bounds)
    if not names:
        raise ValueError("indice Copernicus DEM senza tile per la copertura italiana")

    def fetch_tile(name: str) -> dict[str, Any]:
        path = tile_dir / f"{name}.tif"
        url = f"{TILE_URL_ROOT}/{name}/{name}.tif"
        if refresh or not path.is_file():
            _download(url, path)
        _validate_tile(path)
        return _file_record(path, url)

    with ThreadPoolExecutor(max_workers=8) as executor:
        tile_records = list(executor.map(fetch_tile, names))

    return {
        "source": COPERNICUS_DEM_GLO90,
        "files": [
            _file_record(TILE_LIST_PATH, TILE_LIST_URL),
            *tile_records,
        ],
        "tiles": len(tile_records),
    }


def sample_elevation_points(
    points: list[tuple[float, float]],
    tile_dir: Path = DEFAULT_TILE_DIR,
) -> list[float | None]:
    """Sample GLO-90 raster values at WGS84 (longitude, latitude) points."""
    results: list[float | None] = [None] * len(points)
    grouped: dict[str, list[tuple[int, tuple[float, float]]]] = {}
    for index, (longitude, latitude) in enumerate(points):
        name = tile_name(latitude, longitude)
        grouped.setdefault(name, []).append((index, (longitude, latitude)))

    for name in sorted(grouped):
        path = tile_dir / f"{name}.tif"
        if not path.is_file():
            raise FileNotFoundError(f"tile Copernicus DEM assente: {path}")
        _validate_tile(path)
        with rasterio.open(path) as dataset:
            tile_points = [point for _, point in grouped[name]]
            samples = dataset.sample(tile_points, masked=True)
            for (index, _), sample in zip(grouped[name], samples):
                raw_value = sample[0]
                if np.ma.is_masked(raw_value):
                    continue
                value = float(raw_value)
                if math.isfinite(value) and (
                    dataset.nodata is None or value != dataset.nodata
                ):
                    results[index] = value
    return results
