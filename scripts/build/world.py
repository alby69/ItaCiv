"""Build and validate the base odd-r hex world from official boundaries."""

from __future__ import annotations

import gzip
import io
import json
import math
import statistics
import zipfile
from collections import Counter
from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import shapefile
from pyproj import Transformer
from shapely import make_valid, transform as transform_geometry
from shapely.geometry import Point, Polygon, box, shape as shapely_shape
from shapely.geometry.base import BaseGeometry
from shapely.ops import unary_union
from shapely.prepared import PreparedGeometry, prep
from shapely.strtree import STRtree

from scripts.core.hexgrid import HexGrid
from scripts.core.io import atomic_write_bytes, atomic_write_json
from scripts.sources.copernicus_dem import (
    DEFAULT_TILE_DIR as DEFAULT_DEM_TILE_DIR,
    sample_elevation_points,
)
from scripts.sources.esa_worldcover import (
    DEFAULT_GRID_PATH as DEFAULT_WORLDCOVER_GRID,
    ESA_WORLDCOVER,
    LAND_COVER_CLASSES,
    WorldCoverSampler,
    dominant_land_cover,
)
from scripts.sources.natural_earth import NATURAL_EARTH_LAND


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_BOUNDARIES = ROOT / "data/raw/Limiti01012026_g.zip"
DEFAULT_LAND = ROOT / "data/raw" / NATURAL_EARTH_LAND.filename
DEFAULT_WORLD = ROOT / "web/data/world.json"
DEFAULT_RESOLUTION_REPORT = ROOT / "data/interim/world_resolution_report.json"
RESOLUTION_CANDIDATES_KM = (5.0, 7.5, 10.0)
DEFAULT_MARGIN_KM = 30.0
MAX_WORLD_BYTES = 10 * 1024 * 1024
REGION_STEM = "Reg01012026_g/Reg01012026_g_WGS84"
MUNICIPAL_STEM = "Com01012026_g/Com01012026_g_WGS84"
METRIC_CRS = "EPSG:3035"
GEOGRAPHIC_CRS = "EPSG:4326"
WATER_TABLE = [
    {"id": 0, "name": "terra"},
    {"id": 1, "name": "acqua"},
]
COVER_TABLE = [
    {"id": 0, "name": "sconosciuta"},
    *[
        {"id": code, "name": name}
        for code, name in LAND_COVER_CLASSES
    ],
]
WORLD_SOURCES = [
    "istat_municipal_boundaries_2026",
    NATURAL_EARTH_LAND.id,
    "copernicus_dem_glo90",
    ESA_WORLDCOVER.id,
]


@dataclass(frozen=True)
class _Region:
    code: int
    name: str
    geometry: BaseGeometry


@dataclass(frozen=True)
class _Geographies:
    regions: tuple[_Region, ...]
    italy: BaseGeometry
    italian_land: PreparedGeometry
    region_tree: STRtree
    municipality_tree: STRtree
    municipality_region_codes: tuple[int, ...]
    context_land: PreparedGeometry
    geographic_bounds: tuple[float, float, float, float]
    projected_bounds: tuple[float, float, float, float]
    geometry_repairs: int


def _read_shapefile(
    archive: zipfile.ZipFile,
    stem: str,
    *,
    encoding: str = "utf-8",
) -> Iterator[tuple[dict[str, Any], BaseGeometry]]:
    try:
        reader = shapefile.Reader(
            shp=io.BytesIO(archive.read(f"{stem}.shp")),
            shx=io.BytesIO(archive.read(f"{stem}.shx")),
            dbf=io.BytesIO(archive.read(f"{stem}.dbf")),
            encoding=encoding,
        )
    except KeyError as error:
        raise ValueError(f"{archive.filename}: layer {stem} incompleto") from error
    try:
        field_names = [field[0] for field in reader.fields[1:]]
        for item in reader.iterShapeRecords():
            record = dict(zip(field_names, item.record))
            geometry = shapely_shape(item.shape.__geo_interface__)
            if geometry.is_empty:
                raise ValueError(f"{stem}: geometria vuota")
            yield record, geometry
    finally:
        reader.close()


def _project(
    geometry: BaseGeometry,
    transformer: Transformer,
) -> tuple[BaseGeometry, int]:
    repairs = 0
    if not geometry.is_valid:
        geometry = make_valid(geometry)
        repairs += 1
    projected = transform_geometry(
        geometry,
        transformer.transform,
        interleaved=False,
    )
    if not projected.is_valid:
        projected = make_valid(projected)
        repairs += 1
    if projected.is_empty or not projected.is_valid:
        raise ValueError("geometria non valida dopo la proiezione EPSG:3035")
    return projected, repairs


def _load_geographies(
    boundaries_archive: Path,
    natural_earth_archive: Path,
) -> _Geographies:
    boundary_to_metric = Transformer.from_crs(
        "EPSG:32632",
        METRIC_CRS,
        always_xy=True,
    )
    boundary_to_geographic = Transformer.from_crs(
        "EPSG:32632",
        GEOGRAPHIC_CRS,
        always_xy=True,
    )
    natural_earth_to_metric = Transformer.from_crs(
        GEOGRAPHIC_CRS,
        METRIC_CRS,
        always_xy=True,
    )
    try:
        with zipfile.ZipFile(boundaries_archive) as archive:
            region_rows = list(_read_shapefile(archive, REGION_STEM))
            municipality_rows = list(_read_shapefile(archive, MUNICIPAL_STEM))
    except zipfile.BadZipFile as error:
        raise ValueError(f"{boundaries_archive}: archivio ZIP non valido") from error

    regions: list[_Region] = []
    geometry_repairs = 0
    seen_region_codes: set[int] = set()
    for record, geometry in region_rows:
        code = int(record["COD_REG"])
        if code in seen_region_codes:
            raise ValueError(f"codice regionale duplicato nei confini: {code}")
        seen_region_codes.add(code)
        projected_region, repair_count = _project(geometry, boundary_to_metric)
        geometry_repairs += repair_count
        regions.append(
            _Region(
                code=code,
                name=str(record["DEN_REG"]).strip(),
                geometry=projected_region,
            )
        )
    regions.sort(key=lambda region: region.code)
    if len(regions) != 20:
        raise ValueError(f"attese 20 regioni, trovate {len(regions)}")

    municipalities: list[BaseGeometry] = []
    municipality_region_codes: list[int] = []
    seen_municipality_codes: set[str] = set()
    geographic_bounds = [math.inf, math.inf, -math.inf, -math.inf]
    for record, geometry in municipality_rows:
        code = str(record["PRO_COM_T"]).strip().zfill(6)
        if len(code) != 6 or not code.isdigit():
            raise ValueError(f"codice comunale non valido nei confini: {code!r}")
        if code in seen_municipality_codes:
            raise ValueError(f"codice comunale duplicato nei confini: {code}")
        seen_municipality_codes.add(code)
        region_code = int(record["COD_REG"])
        if region_code not in seen_region_codes:
            raise ValueError(f"comune {code}: codice regionale sconosciuto {region_code}")
        municipality_region_codes.append(region_code)
        geographic_geometry = transform_geometry(
            geometry,
            boundary_to_geographic.transform,
            interleaved=False,
        )
        min_x, min_y, max_x, max_y = geographic_geometry.bounds
        geographic_bounds[0] = min(geographic_bounds[0], min_x)
        geographic_bounds[1] = min(geographic_bounds[1], min_y)
        geographic_bounds[2] = max(geographic_bounds[2], max_x)
        geographic_bounds[3] = max(geographic_bounds[3], max_y)
        projected_municipality, repair_count = _project(
            geometry,
            boundary_to_metric,
        )
        geometry_repairs += repair_count
        municipalities.append(projected_municipality)
    if len(municipalities) != 7896:
        raise ValueError(f"attesi 7.896 comuni, trovati {len(municipalities)}")

    italy = unary_union(municipalities)
    if italy.is_empty or not italy.is_valid:
        raise ValueError("unione dei confini comunali non valida")
    projected_bounds = italy.bounds
    region_geometries = [region.geometry for region in regions]
    region_tree = STRtree(region_geometries)

    min_lon, min_lat, max_lon, max_lat = geographic_bounds
    clip = box(
        max(-180.0, min_lon - 4.0),
        max(-90.0, min_lat - 4.0),
        min(180.0, max_lon + 4.0),
        min(90.0, max_lat + 4.0),
    )
    context_geometries: list[BaseGeometry] = []
    try:
        with zipfile.ZipFile(natural_earth_archive) as archive:
            shp_members = [
                member for member in archive.namelist()
                if member.lower().endswith(".shp")
            ]
            if len(shp_members) != 1:
                raise ValueError(
                    f"{natural_earth_archive}: atteso un solo shapefile, trovati "
                    f"{len(shp_members)}"
                )
            stem = shp_members[0][:-4]
            for _, geometry in _read_shapefile(archive, stem):
                if not geometry.intersects(clip):
                    continue
                clipped = geometry.intersection(clip)
                if clipped.is_empty:
                    continue
                projected_context, repair_count = _project(
                    clipped,
                    natural_earth_to_metric,
                )
                geometry_repairs += repair_count
                context_geometries.append(projected_context)
    except zipfile.BadZipFile as error:
        raise ValueError(f"{natural_earth_archive}: archivio ZIP non valido") from error
    if not context_geometries:
        raise ValueError("Natural Earth non copre il contesto geografico italiano")

    context_land = prep(unary_union(context_geometries))
    return _Geographies(
        regions=tuple(regions),
        italy=italy,
        italian_land=prep(italy),
        region_tree=region_tree,
        municipality_tree=STRtree(municipalities),
        municipality_region_codes=tuple(municipality_region_codes),
        context_land=context_land,
        geographic_bounds=tuple(geographic_bounds),
        projected_bounds=projected_bounds,
        geometry_repairs=geometry_repairs,
    )


def _grid_for_bounds(
    projected_bounds: tuple[float, float, float, float],
    radius_km: float,
    margin_km: float,
) -> tuple[HexGrid, float, float, dict[str, float]]:
    if (
        type(radius_km) not in (int, float)
        or not math.isfinite(radius_km)
        or radius_km <= 0
        or type(margin_km) not in (int, float)
        or not math.isfinite(margin_km)
        or margin_km < 0
    ):
        raise ValueError(
            "raggio positivo e margine non negativo devono essere finiti"
        )
    min_x, min_y, max_x, max_y = projected_bounds
    radius_m = radius_km * 1000
    step_x_m = math.sqrt(3) * radius_m
    target_width_m = max_x - min_x + 2 * margin_km * 1000
    target_height_m = max_y - min_y + 2 * margin_km * 1000
    cols = math.ceil(target_width_m / step_x_m) + 1
    rows = math.ceil(target_height_m / (1.5 * radius_m)) + 1
    target_left = min_x - margin_km * 1000
    target_top = max_y + margin_km * 1000
    origin_easting = target_left + step_x_m / 2
    origin_northing = target_top - radius_m
    grid = HexGrid(radius_km=radius_km, cols=cols, rows=rows)

    grid_left = origin_easting - step_x_m / 2
    grid_right = max(
        origin_easting
        + step_x_m * (col + 0.5 * (row % 2))
        + step_x_m / 2
        for row in (0, 1)
        for col in (cols - 1,)
        if row < rows
    )
    grid_top = origin_northing + radius_m
    grid_bottom = origin_northing - 1.5 * radius_m * (rows - 1) - radius_m
    extent = {
        "width": (grid_right - grid_left) / 1000,
        "height": (grid_top - grid_bottom) / 1000,
        "margin": margin_km,
    }
    if (
        grid_left > target_left + 1e-6
        or grid_right < max_x + margin_km * 1000 - 1e-6
        or grid_bottom > min_y - margin_km * 1000 + 1e-6
        or grid_top < max_y + margin_km * 1000 - 1e-6
    ):
        raise ValueError("la griglia non copre l'estensione territoriale richiesta")
    return grid, origin_easting, origin_northing, extent


def _hexagon_projected(
    grid: HexGrid,
    row: int,
    col: int,
    origin_easting: float,
    origin_northing: float,
) -> Polygon:
    vertices = grid.vertices_km(row, col)
    return Polygon(
        [
            (
                origin_easting + x_km * 1000,
                origin_northing - y_km * 1000,
            )
            for x_km, y_km in vertices
        ]
    )


def _sample_points(
    grid: HexGrid,
    row: int,
    col: int,
    origin_easting: float,
    origin_northing: float,
) -> tuple[Point, ...]:
    center_x, center_y = grid.center_km(row, col)
    local_points = [(center_x, center_y)]
    local_points.extend(
        (
            center_x + grid.radius_km * 0.5 * math.cos(angle * math.pi / 3),
            center_y + grid.radius_km * 0.5 * math.sin(angle * math.pi / 3),
        )
        for angle in range(6)
    )
    return tuple(
        Point(
            origin_easting + x_km * 1000,
            origin_northing - y_km * 1000,
        )
        for x_km, y_km in local_points
    )


def _region_for_point(point: Point, geographies: _Geographies) -> int | None:
    matches = [
        geographies.regions[int(index)].code
        for index in geographies.region_tree.query(point)
        if geographies.regions[int(index)].geometry.covers(point)
    ]
    return min(matches) if matches else None


def _choose_sampled_region(
    sampled_regions: list[int | None],
    region_areas: dict[int, float],
) -> int:
    counts = Counter(code for code in sampled_regions if code is not None)
    if counts:
        largest_count = max(counts.values())
        tied = {code for code, count in counts.items() if count == largest_count}
        center_region = sampled_regions[0]
        if center_region in tied:
            return center_region
        return min(tied)
    if not region_areas:
        raise ValueError("cella con terra italiana priva di regione assegnabile")
    largest_area = max(region_areas.values())
    return min(
        code
        for code, area in region_areas.items()
        if math.isclose(area, largest_area, rel_tol=0, abs_tol=1e-6)
    )


def _build_world_data(
    geographies: _Geographies,
    radius_km: float,
    *,
    margin_km: float = DEFAULT_MARGIN_KM,
    dem_tile_dir: Path = DEFAULT_DEM_TILE_DIR,
    worldcover_sampler: WorldCoverSampler,
) -> dict[str, Any]:
    grid, origin_easting, origin_northing, extent = _grid_for_bounds(
        geographies.projected_bounds,
        radius_km,
        margin_km,
    )
    region_index = {
        region.code: index for index, region in enumerate(geographies.regions)
    }
    owner_region: list[int] = []
    land_area_km2: list[float] = []
    water: list[int] = []
    elevation_m: list[int | None] = []
    cover: list[int] = []
    italian_cells = 0
    context_cells = 0
    water_cells = 0
    sampled_region_fallback_cells = 0
    municipality_region_fallback_cells = 0
    elevation_fallback_cells = 0
    elevation_points_by_cell: dict[int, list[tuple[float, float]]] = {}
    cover_points_by_cell: dict[int, list[tuple[float, float]]] = {}
    elevation_transformer = Transformer.from_crs(
        METRIC_CRS,
        GEOGRAPHIC_CRS,
        always_xy=True,
    )
    total_italian_area = geographies.italy.area / 1_000_000

    for row in range(grid.rows):
        for col in range(grid.cols):
            hexagon = _hexagon_projected(
                grid,
                row,
                col,
                origin_easting,
                origin_northing,
            )
            if geographies.italian_land.intersects(hexagon):
                italian_intersection = geographies.italy.intersection(hexagon)
                italian_area_m2 = italian_intersection.area
            else:
                italian_intersection = None
                italian_area_m2 = 0.0
            if italian_area_m2 > 0:
                samples = _sample_points(
                    grid,
                    row,
                    col,
                    origin_easting,
                    origin_northing,
                )
                cell_index = len(owner_region)
                elevation_coordinates = [
                    elevation_transformer.transform(point.x, point.y)
                    for point in samples
                    if geographies.italian_land.covers(point)
                ]
                if not elevation_coordinates:
                    if italian_intersection is None:
                        raise ValueError(
                            "intersezione italiana mancante per cella terrestre"
                        )
                    representative_point = italian_intersection.representative_point()
                    elevation_coordinates.append(
                        elevation_transformer.transform(
                            representative_point.x,
                            representative_point.y,
                        )
                    )
                    elevation_fallback_cells += 1
                if elevation_coordinates:
                    elevation_points_by_cell[cell_index] = elevation_coordinates
                    cover_points_by_cell[cell_index] = elevation_coordinates
                sampled_regions = [
                    _region_for_point(point, geographies) for point in samples
                ]
                region_areas: dict[int, float] = {}
                if not any(code is not None for code in sampled_regions):
                    sampled_region_fallback_cells += 1
                for index in geographies.region_tree.query(hexagon):
                    region = geographies.regions[int(index)]
                    area = region.geometry.intersection(hexagon).area
                    if area > 0:
                        region_areas[region.code] = area
                if not region_areas:
                    for index in geographies.municipality_tree.query(hexagon):
                        area = geographies.municipality_tree.geometries[
                            int(index)
                        ].intersection(hexagon).area
                        if area > 0:
                            region_code = geographies.municipality_region_codes[
                                int(index)
                            ]
                            region_areas[region_code] = (
                                region_areas.get(region_code, 0.0) + area
                            )
                    municipality_region_fallback_cells += 1
                selected_region = _choose_sampled_region(
                    sampled_regions,
                    region_areas,
                )
                owner_region.append(region_index[selected_region])
                land_area_km2.append(round(italian_area_m2 / 1_000_000, 6))
                land_sample_count = sum(
                    geographies.context_land.covers(point) for point in samples
                )
                water.append(0 if land_sample_count >= 4 else 1)
                elevation_m.append(None)
                cover.append(0)
                italian_cells += 1
                continue

            samples = _sample_points(
                grid,
                row,
                col,
                origin_easting,
                origin_northing,
            )
            land_sample_count = sum(
                geographies.context_land.covers(point) for point in samples
            )
            if land_sample_count >= 4:
                owner_region.append(-2)
                water.append(0)
                context_cells += 1
            else:
                owner_region.append(-1)
                water.append(1)
                water_cells += 1
            land_area_km2.append(0.0)
            elevation_m.append(None)
            cover.append(0)

    flat_elevation_points = [
        point
        for cell_points in elevation_points_by_cell.values()
        for point in cell_points
    ]
    sampled_elevations = sample_elevation_points(
        flat_elevation_points,
        dem_tile_dir,
    )
    sample_offset = 0
    elevation_sampled_cells = 0
    for cell_index, cell_points in elevation_points_by_cell.items():
        sample_count = len(cell_points)
        valid_elevations = [
            value
            for value in sampled_elevations[
                sample_offset : sample_offset + sample_count
            ]
            if value is not None
        ]
        if valid_elevations:
            elevation_m[cell_index] = round(statistics.median(valid_elevations))
            elevation_sampled_cells += 1
        sample_offset += sample_count
    if sample_offset != len(sampled_elevations) or elevation_sampled_cells == 0:
        raise ValueError("campionamento Copernicus DEM senza valori terrestri")

    flat_cover_points = [
        point
        for cell_points in cover_points_by_cell.values()
        for point in cell_points
    ]
    sampled_cover = worldcover_sampler.sample(flat_cover_points)
    cover_values, cover_tiles = sampled_cover
    cover_offset = 0
    cover_sampled_cells = 0
    for cell_index, cell_points in cover_points_by_cell.items():
        sample_count = len(cell_points)
        cell_cover = cover_values[cover_offset : cover_offset + sample_count]
        cover[cell_index] = dominant_land_cover(cell_cover)
        if any(value is not None for value in cell_cover):
            cover_sampled_cells += 1
        cover_offset += sample_count
    if cover_offset != len(cover_values) or cover_sampled_cells == 0:
        raise ValueError("campionamento ESA WorldCover senza classi valide")

    cells = grid.cell_count
    if not (
        len(owner_region)
        == len(land_area_km2)
        == len(water)
        == len(elevation_m)
        == len(cover)
        == cells
    ):
        raise ValueError("array world.json con lunghezze non coerenti")
    actual_italian_area = sum(land_area_km2)
    if not math.isclose(
        actual_italian_area,
        total_italian_area,
        rel_tol=1e-8,
        abs_tol=0.01,
    ):
        raise ValueError(
            "area italiana non conservata nella griglia "
            f"({actual_italian_area:.6f} contro {total_italian_area:.6f} km²)"
        )

    return {
        "version": 1,
        "crs": METRIC_CRS,
        "units": "km",
        "origin_m": {
            "easting": round(origin_easting, 3),
            "northing": round(origin_northing, 3),
        },
        "extent_km": {
            key: round(value, 6) for key, value in extent.items()
        },
        "grid": {
            "layout": "odd-r-pointy-top",
            "radius_km": radius_km,
            "cols": grid.cols,
            "rows": grid.rows,
        },
        "sources": WORLD_SOURCES,
        "regions": [
            {"code": f"{region.code:02d}", "name": region.name}
            for region in geographies.regions
        ],
        "owner_region": owner_region,
        "land_area_km2": land_area_km2,
        "water": water,
        "elevation_m": elevation_m,
        "cover": cover,
        "tables": {
            "water": WATER_TABLE,
            "cover": COVER_TABLE,
        },
        "_build_counts": {
            "italian_cells": italian_cells,
            "context_cells": context_cells,
            "water_cells": water_cells,
            "geometry_repairs": geographies.geometry_repairs,
            "sampled_region_fallback_cells": sampled_region_fallback_cells,
            "municipality_region_fallback_cells": municipality_region_fallback_cells,
            "elevation_fallback_cells": elevation_fallback_cells,
            "elevation_sampled_cells": elevation_sampled_cells,
            "elevation_missing_cells": italian_cells - elevation_sampled_cells,
            "elevation_sample_points": len(flat_elevation_points),
            "cover_sampled_cells": cover_sampled_cells,
            "cover_missing_cells": italian_cells - cover_sampled_cells,
            "cover_sample_points": len(flat_cover_points),
            "cover_tiles": cover_tiles,
        },
    }


def validate_world(world: dict[str, Any]) -> None:
    required = {
        "version",
        "crs",
        "units",
        "origin_m",
        "extent_km",
        "grid",
        "sources",
        "regions",
        "owner_region",
        "land_area_km2",
        "water",
        "elevation_m",
        "cover",
        "tables",
    }
    if not isinstance(world, dict) or set(world) != required:
        raise ValueError("world.json: campi non conformi al contratto")
    grid_data = world["grid"]
    if not isinstance(grid_data, dict) or set(grid_data) != {
        "layout",
        "radius_km",
        "cols",
        "rows",
    }:
        raise ValueError("world.json: grid deve essere un oggetto")
    if (
        world["version"] != 1
        or world["crs"] != METRIC_CRS
        or world["units"] != "km"
        or grid_data.get("layout") != "odd-r-pointy-top"
    ):
        raise ValueError("world.json: versione, proiezione o griglia non supportata")
    if world["sources"] != WORLD_SOURCES:
        raise ValueError("world.json: fonti geografiche non conformi")
    if (
        not isinstance(world["origin_m"], dict)
        or set(world["origin_m"]) != {"easting", "northing"}
        or any(
            type(value) not in (int, float) or not math.isfinite(value)
            for value in world["origin_m"].values()
        )
    ):
        raise ValueError("world.json: origin_m non valido")
    if (
        not isinstance(world["extent_km"], dict)
        or set(world["extent_km"]) != {"width", "height", "margin"}
        or any(
            type(value) not in (int, float)
            or not math.isfinite(value)
            or value < 0
            for value in world["extent_km"].values()
        )
    ):
        raise ValueError("world.json: extent_km non valido")
    grid = HexGrid(
        radius_km=grid_data["radius_km"],
        cols=grid_data["cols"],
        rows=grid_data["rows"],
    )
    regions = world["regions"]
    if (
        not isinstance(regions, list)
        or len(regions) != 20
        or any(
            not isinstance(region, dict)
            or not isinstance(region.get("code"), str)
            or len(region["code"]) != 2
            or not isinstance(region.get("name"), str)
            or not region["name"]
            for region in regions
        )
        or [region["code"] for region in regions]
        != [f"{code:02d}" for code in range(1, 21)]
    ):
        raise ValueError("world.json: attese 20 regioni ISTAT univoche")

    arrays = (
        "owner_region",
        "land_area_km2",
        "water",
        "elevation_m",
        "cover",
    )
    if any(not isinstance(world[key], list) or len(world[key]) != grid.cell_count for key in arrays):
        raise ValueError("world.json: lunghezza degli array diversa da cols * rows")
    region_count = len(regions)
    for index, owner in enumerate(world["owner_region"]):
        if type(owner) is not int or owner < -2 or owner >= region_count:
            raise ValueError(f"world.json: owner_region non valido alla cella {index}")
    for index, area in enumerate(world["land_area_km2"]):
        if type(area) not in (int, float) or not math.isfinite(area) or area < 0:
            raise ValueError(f"world.json: area non valida alla cella {index}")
        if area > 0 and world["owner_region"][index] < 0:
            raise ValueError(f"world.json: area italiana senza regione alla cella {index}")
        if area == 0 and world["owner_region"][index] >= 0:
            raise ValueError(f"world.json: regione senza area italiana alla cella {index}")
    tables = world["tables"]
    if (
        not isinstance(tables, dict)
        or set(tables) != {"water", "cover"}
        or not isinstance(tables["water"], list)
        or not isinstance(tables["cover"], list)
    ):
        raise ValueError("world.json: tabelle di codifica non valide")
    if any(
        not isinstance(row, dict)
        or type(row.get("id")) is not int
        or not isinstance(row.get("name"), str)
        or not row["name"]
        for rows in tables.values()
        for row in rows
    ):
        raise ValueError("world.json: riga di tabella non valida")
    valid_water_ids = {row["id"] for row in tables["water"]}
    valid_cover_ids = {row["id"] for row in tables["cover"]}
    if any(
        type(value) is not int or value not in valid_water_ids
        for value in world["water"]
    ):
        raise ValueError("world.json: ID acqua non presente nella tabella")
    if any(
        (owner == -1 and water_id != 1)
        or (owner == -2 and water_id != 0)
        for owner, water_id in zip(world["owner_region"], world["water"])
    ):
        raise ValueError("world.json: classificazione terra/acqua incoerente")
    if any(
        value is not None
        and (
            type(value) not in (int, float)
            or not math.isfinite(value)
        )
        for value in world["elevation_m"]
    ):
        raise ValueError("world.json: elevazione non valida")
    if any(
        type(value) is not int or value not in valid_cover_ids
        for value in world["cover"]
    ):
        raise ValueError("world.json: ID copertura non presente nella tabella")


def _compact_world_bytes(world: dict[str, Any]) -> bytes:
    public_world = {key: value for key, value in world.items() if not key.startswith("_")}
    validate_world(public_world)
    return json.dumps(
        public_world,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8") + b"\n"


def build_world(
    boundaries_archive: Path = DEFAULT_BOUNDARIES,
    natural_earth_archive: Path = DEFAULT_LAND,
    output: Path = DEFAULT_WORLD,
    report_path: Path = DEFAULT_RESOLUTION_REPORT,
    dem_tile_dir: Path = DEFAULT_DEM_TILE_DIR,
    worldcover_grid_path: Path = DEFAULT_WORLDCOVER_GRID,
) -> dict[str, Any]:
    geographies = _load_geographies(boundaries_archive, natural_earth_archive)
    comparison: list[dict[str, Any]] = []
    chosen_world: dict[str, Any] | None = None
    chosen_content: bytes | None = None
    selected_radius: float | None = None

    with WorldCoverSampler(worldcover_grid_path) as cover_sampler:
        for radius_km in RESOLUTION_CANDIDATES_KM:
            world = _build_world_data(
                geographies,
                radius_km,
                dem_tile_dir=dem_tile_dir,
                worldcover_sampler=cover_sampler,
            )
            content = _compact_world_bytes(world)
            compressed_size = len(gzip.compress(content, mtime=0))
            counts = world.pop("_build_counts")
            comparison.append(
                {
                    "radius_km": radius_km,
                    "cols": world["grid"]["cols"],
                    "rows": world["grid"]["rows"],
                    "grid_cells": world["grid"]["cols"] * world["grid"]["rows"],
                    **counts,
                    "italian_land_area_km2": round(
                        sum(world["land_area_km2"]),
                        6,
                    ),
                    "json_bytes": len(content),
                    "gzip_bytes": compressed_size,
                }
            )
            if selected_radius is None and len(content) <= MAX_WORLD_BYTES:
                selected_radius = radius_km
                chosen_world = world
                chosen_content = content

    if chosen_world is None or chosen_content is None or selected_radius is None:
        raise ValueError("nessuna risoluzione rispetta il budget di 10 MB")
    atomic_write_bytes(output, chosen_content)
    report = {
        "version": 1,
        "selected_radius_km": selected_radius,
        "selection_rule": (
            "risoluzione più fine con world.json sotto il budget non compresso di "
            f"{MAX_WORLD_BYTES} byte"
        ),
        "resolutions": comparison,
    }
    atomic_write_json(report_path, report)
    return report
