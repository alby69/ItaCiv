"""Build calibrated hexagonal population lenses from ISTAT data."""

from __future__ import annotations

import gzip
import hashlib
import io
import json
import math
import zipfile
from collections import defaultdict
from pathlib import Path
from typing import Any

import shapefile
from pyproj import Transformer
from shapely import make_valid, transform as transform_geometry
from shapely.geometry import Point, Polygon, box, shape as shapely_shape
from shapely.geometry.base import BaseGeometry
from shapely.strtree import STRtree

from scripts.build.world import DEFAULT_BOUNDARIES, METRIC_CRS, validate_world
from scripts.core.hexgrid import HexGrid
from scripts.core.io import atomic_write_json
from scripts.sources.istat_population_grid import (
    DEFAULT_GRID as DEFAULT_POPULATION_GRID,
    iter_population_grid,
    parse_grid_id,
    validate_population_grid,
)


ROOT = Path(__file__).resolve().parents[2]
DEFAULT_INTERIM = ROOT / "data/interim/population_municipal_2026.jsonl.gz"
DEFAULT_WORLD = ROOT / "web/data/world.json"
DEFAULT_OUTPUT = ROOT / "web/data/lenses.json"
DEFAULT_REPORT = ROOT / "data/interim/population_lenses_report.json"
MUNICIPAL_STEM = "Com01012026_g/Com01012026_g_WGS84"
POPULATION_SOURCES = [
    "istat_posas_municipal_2026",
    "istat_population_grid_2021",
    "istat_municipal_boundaries_2026",
]
AGE_65_PLUS_SOURCES = [
    "istat_posas_municipal_2026",
    "istat_population_grid_2021",
    "istat_municipal_boundaries_2026",
]
COLOR_RAMP = ["#eff6e8", "#cfe5b4", "#91c47b", "#4d9b66", "#176b4d"]


def _read_municipality_geometries(
    path: Path,
) -> tuple[dict[str, BaseGeometry], int]:
    transformer = Transformer.from_crs(
        "EPSG:32632",
        METRIC_CRS,
        always_xy=True,
    )
    geometries: dict[str, BaseGeometry] = {}
    repairs = 0
    try:
        with zipfile.ZipFile(path) as archive:
            reader = shapefile.Reader(
                shp=io.BytesIO(archive.read(f"{MUNICIPAL_STEM}.shp")),
                shx=io.BytesIO(archive.read(f"{MUNICIPAL_STEM}.shx")),
                dbf=io.BytesIO(archive.read(f"{MUNICIPAL_STEM}.dbf")),
                encoding="utf-8",
            )
            try:
                field_names = [field[0] for field in reader.fields[1:]]
                if "PRO_COM_T" not in field_names:
                    raise ValueError(f"{path}: campo PRO_COM_T assente")
                code_index = field_names.index("PRO_COM_T")
                for item in reader.iterShapeRecords():
                    code = str(item.record[code_index]).strip().zfill(6)
                    if len(code) != 6 or not code.isdigit():
                        raise ValueError(f"{path}: codice comunale non valido {code!r}")
                    if code in geometries:
                        raise ValueError(f"{path}: codice comunale duplicato {code}")
                    geometry = shapely_shape(item.shape.__geo_interface__)
                    if geometry.is_empty:
                        raise ValueError(f"{path}: geometria vuota per il comune {code}")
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
                        raise ValueError(
                            f"{path}: geometria non valida per il comune {code}"
                        )
                    geometries[code] = projected
            finally:
                reader.close()
    except KeyError as error:
        raise ValueError(f"{path}: layer comunale ISTAT 2026 incompleto") from error
    except zipfile.BadZipFile as error:
        raise ValueError(f"{path}: archivio confini non valido") from error
    if len(geometries) != 7896:
        raise ValueError(
            f"{path}: attesi 7.896 confini comunali, trovati {len(geometries)}"
        )
    return geometries, repairs


def read_municipal_totals(path: Path) -> tuple[dict[str, int], dict[str, int]]:
    population: dict[str, int] = {}
    age_65_plus: dict[str, int] = defaultdict(int)
    age_rows: dict[str, int] = defaultdict(int)
    try:
        with gzip.open(path, "rt", encoding="utf-8") as source:
            for line_number, line in enumerate(source, start=1):
                try:
                    record = json.loads(line)
                except json.JSONDecodeError as error:
                    raise ValueError(
                        f"{path}:{line_number}: record interim non valido"
                    ) from error
                if not isinstance(record, dict):
                    raise ValueError(f"{path}:{line_number}: record interim non valido")
                code = record.get("codice_comune")
                age = record.get("eta")
                count = record.get("totale")
                if (
                    not isinstance(code, str)
                    or len(code) != 6
                    or not code.isdigit()
                    or type(age) is not int
                    or type(count) is not int
                    or count < 0
                ):
                    raise ValueError(f"{path}:{line_number}: campi interim non validi")
                if age == 999:
                    if code in population:
                        raise ValueError(f"{path}:{line_number}: totale duplicato {code}")
                    population[code] = count
                elif 65 <= age <= 100:
                    age_65_plus[code] += count
                if age != 999:
                    age_rows[code] += 1
    except (OSError, EOFError) as error:
        raise ValueError(f"{path}: interim comunale non leggibile") from error

    if len(population) != 7896:
        raise ValueError(
            f"{path}: attesi 7.896 totali comunali, trovati {len(population)}"
        )
    if set(age_rows) != set(population) or any(
        age_rows[code] != 101 for code in population
    ):
        raise ValueError(f"{path}: classi d'età comunali incomplete")
    if set(age_65_plus) != set(population):
        raise ValueError(f"{path}: dati comunali 65+ incompleti")
    if any(age_65_plus[code] > population[code] for code in population):
        raise ValueError(f"{path}: totale comunale 65+ superiore alla popolazione")
    return population, dict(age_65_plus)


def _municipality_for_cell(
    easting: int,
    northing: int,
    tree: STRtree,
    codes: list[str],
    geometries: dict[str, BaseGeometry],
) -> tuple[str | None, bool]:
    center = Point(easting + 500, northing + 500)
    containing = [
        int(index)
        for index in tree.query(center)
        if geometries[codes[int(index)]].covers(center)
    ]
    if containing:
        return min(codes[index] for index in containing), False

    cell = box(easting, northing, easting + 1000, northing + 1000)
    overlaps = []
    for index in tree.query(cell):
        code = codes[int(index)]
        area = geometries[code].intersection(cell).area
        if area > 0:
            overlaps.append((area, code))
    if not overlaps:
        return None, False
    largest_area = max(area for area, _ in overlaps)
    return (
        min(
            code
            for area, code in overlaps
            if math.isclose(area, largest_area, rel_tol=0, abs_tol=1e-6)
        ),
        True,
    )


def _grid_weights_by_municipality(
    path: Path,
    world: dict[str, Any],
    geometries: dict[str, BaseGeometry],
) -> tuple[
    dict[str, dict[int, int]],
    dict[str, dict[int, int]],
    dict[str, int],
]:
    grid_data = world["grid"]
    grid = HexGrid(
        radius_km=grid_data["radius_km"],
        cols=grid_data["cols"],
        rows=grid_data["rows"],
    )
    origin_easting = world["origin_m"]["easting"]
    origin_northing = world["origin_m"]["northing"]
    italian_indices = [
        index
        for index, (owner, area) in enumerate(
            zip(world["owner_region"], world["land_area_km2"])
        )
        if owner >= 0 and area > 0
    ]
    hexagons = {
        index: _hexagon(grid, index, origin_easting, origin_northing)
        for index in italian_indices
    }
    hex_codes = list(hexagons)
    hex_tree = STRtree([hexagons[index] for index in hex_codes])
    codes = sorted(geometries)
    tree = STRtree([geometries[code] for code in codes])
    population_weights: dict[str, dict[int, int]] = defaultdict(
        lambda: defaultdict(int)
    )
    age_weights: dict[str, dict[int, int]] = defaultdict(lambda: defaultdict(int))
    stats = {
        "grid_cells": 0,
        "assigned_grid_cells": 0,
        "area_assigned_grid_cells": 0,
        "area_assigned_hex_cells": 0,
        "unassigned_grid_cells": 0,
        "unassigned_grid_population": 0,
    }

    for record in iter_population_grid(path):
        easting, northing = parse_grid_id(record["grid_id"])
        municipality, used_area_assignment = _municipality_for_cell(
            easting,
            northing,
            tree,
            codes,
            geometries,
        )
        stats["grid_cells"] += 1
        if municipality is None:
            stats["unassigned_grid_cells"] += 1
            stats["unassigned_grid_population"] += record["population_2021"]
            continue

        x_km = (easting + 500 - origin_easting) / 1000
        y_km = (origin_northing - northing - 500) / 1000
        cell_index = grid.point_to_cell(x_km, y_km)
        if cell_index is None:
            raise ValueError(
                f"{record['grid_id']}: cella fuori dall'estensione di world.json"
            )
        if (
            used_area_assignment
            or world["owner_region"][cell_index] < 0
        ):
            census_cell = box(easting, northing, easting + 1000, northing + 1000)
            municipality_cell = geometries[municipality].intersection(census_cell)
            overlaps = []
            for candidate in hex_tree.query(municipality_cell):
                index = hex_codes[int(candidate)]
                area = municipality_cell.intersection(hexagons[index]).area
                if area > 0:
                    overlaps.append((area, index))
            if not overlaps:
                raise ValueError(
                    f"{record['grid_id']}: nessun esagono terrestre "
                    "interseca il comune assegnato"
                )
            largest_area = max(area for area, _ in overlaps)
            cell_index = min(
                index
                for area, index in overlaps
                if math.isclose(largest_area, area, rel_tol=0, abs_tol=1e-6)
            )
            stats["area_assigned_hex_cells"] += 1
        population_weights[municipality][cell_index] += record["population_2021"]
        age_weights[municipality][cell_index] += record["age_65_plus_2021"]
        stats["assigned_grid_cells"] += 1
        if used_area_assignment:
            stats["area_assigned_grid_cells"] += 1

    return (
        {code: dict(weights) for code, weights in population_weights.items()},
        {code: dict(weights) for code, weights in age_weights.items()},
        stats,
    )


def _hexagon(
    grid: HexGrid,
    index: int,
    origin_easting: float,
    origin_northing: float,
) -> Polygon:
    row, col = grid.row_col(index)
    return Polygon(
        [
            (
                origin_easting + x_km * 1000,
                origin_northing - y_km * 1000,
            )
            for x_km, y_km in grid.vertices_km(row, col)
        ]
    )


def _area_weights_for_municipality(
    geometry: BaseGeometry,
    hexagons: dict[int, BaseGeometry],
    tree: STRtree,
    hex_codes: list[int],
) -> dict[int, int]:
    weights: dict[int, int] = {}
    for candidate in tree.query(geometry):
        index = hex_codes[int(candidate)]
        area_m2 = geometry.intersection(hexagons[index]).area
        weight = round(area_m2 * 1_000_000)
        if weight > 0:
            weights[index] = weight
    return weights


def _allocate_integer(total: int, weights: dict[int, int]) -> dict[int, int]:
    if type(total) is not int or total < 0:
        raise ValueError("totale da distribuire non valido")
    positive = {index: weight for index, weight in weights.items() if weight > 0}
    if total == 0:
        return {index: 0 for index in positive}
    weight_total = sum(positive.values())
    if weight_total <= 0:
        raise ValueError("impossibile distribuire un totale senza pesi positivi")

    allocated: dict[int, int] = {}
    remainders: list[tuple[int, int]] = []
    allocated_total = 0
    for index, weight in positive.items():
        base, remainder = divmod(total * weight, weight_total)
        allocated[index] = base
        allocated_total += base
        remainders.append((remainder, index))
    remaining = total - allocated_total
    for _, index in sorted(remainders, key=lambda item: (-item[0], item[1]))[:remaining]:
        allocated[index] += 1
    if sum(allocated.values()) != total:
        raise ValueError("l'allocazione intera non conserva il totale")
    return allocated


def _allocate_capped(
    total: int,
    weights: dict[int, int],
    capacities: dict[int, int],
) -> dict[int, int]:
    capacity_total = sum(capacities.values())
    if type(total) is not int or total < 0 or total > capacity_total:
        raise ValueError("totale demografico incompatibile con le capacità")
    allocated = {index: 0 for index, capacity in capacities.items() if capacity > 0}
    remaining = total

    while remaining:
        active = {
            index: weight
            for index, weight in weights.items()
            if allocated.get(index, 0) < capacities.get(index, 0) and weight > 0
        }
        if not active:
            active = {
                index: capacities[index] - allocated[index]
                for index in allocated
                if allocated[index] < capacities[index]
            }
        weight_total = sum(active.values())
        if weight_total <= 0:
            raise ValueError("nessuna capacità residua per distribuire la classe d'età")

        saturated = [
            index
            for index, weight in active.items()
            if remaining * weight
            >= (capacities[index] - allocated[index]) * weight_total
        ]
        if saturated:
            for index in saturated:
                amount = capacities[index] - allocated[index]
                allocated[index] += amount
                remaining -= amount
            continue

        remainders: list[tuple[int, int]] = []
        distributed = 0
        for index, weight in active.items():
            base, remainder = divmod(remaining * weight, weight_total)
            allocated[index] += base
            distributed += base
            remainders.append((remainder, index))
        remaining -= distributed
        for _, index in sorted(remainders, key=lambda item: (-item[0], item[1])):
            if remaining == 0:
                break
            if allocated[index] < capacities[index]:
                allocated[index] += 1
                remaining -= 1
        if distributed == 0 and remaining == total:
            raise ValueError("allocazione demografica bloccata")

    if sum(allocated.values()) != total or any(
        allocated.get(index, 0) > capacity
        for index, capacity in capacities.items()
    ):
        raise ValueError("l'allocazione demografica non conserva i vincoli")
    return allocated


def _domain_max(values: list[float], percentile: float) -> float:
    ordered = sorted(value for value in values if value > 0)
    if not ordered:
        return 1.0
    rank = max(0, math.ceil(percentile * len(ordered)) - 1)
    return round(ordered[rank], 6)


def _grid_signature(world: dict[str, Any]) -> dict[str, Any]:
    return {
        "layout": world["grid"]["layout"],
        "radius_km": world["grid"]["radius_km"],
        "cols": world["grid"]["cols"],
        "rows": world["grid"]["rows"],
        "origin_m": world["origin_m"],
    }


def _lens(
    *,
    lens_id: str,
    name: str,
    unit: str,
    value_format: str,
    domain: list[float],
    values: list[int | float | None],
    sources: list[str],
    method: str,
    description: str,
    note: str,
) -> dict[str, Any]:
    return {
        "id": lens_id,
        "group": "population",
        "name": name,
        "unit": unit,
        "format": value_format,
        "scale": "linear",
        "domain": domain,
        "ramp": COLOR_RAMP,
        "higher_is": "neutral",
        "sources": sources,
        "vintage": "2026-01-01",
        "spatial_method": method,
        "description": description,
        "note": note,
        "values": values,
    }


def validate_lenses(
    lenses: dict[str, Any],
    world: dict[str, Any],
    world_sha256: str,
) -> None:
    required = {"version", "world_sha256", "grid", "groups", "build", "lenses"}
    if not isinstance(lenses, dict) or set(lenses) != required:
        raise ValueError("lenses.json: campi non conformi al contratto")
    if lenses["version"] != 1 or lenses["world_sha256"] != world_sha256:
        raise ValueError("lenses.json: versione o hash world.json non coerente")
    if lenses["grid"] != _grid_signature(world):
        raise ValueError("lenses.json: griglia diversa da world.json")
    if lenses["groups"] != [{"id": "population", "name": "Popolazione"}]:
        raise ValueError("lenses.json: gruppi non conformi")
    build = lenses["build"]
    if not isinstance(build, dict):
        raise ValueError("lenses.json: metadati build non validi")
    population_total = build.get("population_2026")
    age_65_plus_total = build.get("age_65_plus_2026")
    if (
        type(population_total) is not int
        or population_total <= 0
        or type(age_65_plus_total) is not int
        or not 0 <= age_65_plus_total <= population_total
    ):
        raise ValueError("lenses.json: totali di controllo non validi")

    rows = lenses["lenses"]
    expected_ids = {"population", "density", "age_65_plus", "percent_over_64"}
    if (
        not isinstance(rows, list)
        or len(rows) != len(expected_ids)
        or {row.get("id") for row in rows if isinstance(row, dict)} != expected_ids
    ):
        raise ValueError("lenses.json: lenti attese mancanti o duplicate")
    by_id = {row["id"]: row for row in rows}
    cell_count = world["grid"]["cols"] * world["grid"]["rows"]
    population_values = by_id["population"].get("values")
    density_values = by_id["density"].get("values")
    age_values = by_id["age_65_plus"].get("values")
    share_values = by_id["percent_over_64"].get("values")
    if any(
        not isinstance(values, list) or len(values) != cell_count
        for values in (population_values, density_values, age_values, share_values)
    ):
        raise ValueError("lenses.json: array non allineati alla griglia")
    if sum(value for value in population_values if type(value) is int) != population_total:
        raise ValueError("lenses.json: popolazione esagonale non riconciliata")
    if sum(value for value in age_values if type(value) is int) != age_65_plus_total:
        raise ValueError("lenses.json: totale 65+ esagonale non riconciliato")

    for index, (owner, land_area, population, density, age_count, share) in enumerate(
        zip(
            world["owner_region"],
            world["land_area_km2"],
            population_values,
            density_values,
            age_values,
            share_values,
        )
    ):
        if owner < 0:
            if any(
                value is not None
                for value in (population, density, age_count, share)
            ):
                raise ValueError(f"lenses.json: valore fuori Italia alla cella {index}")
            continue
        if (
            type(population) is not int
            or population < 0
            or type(age_count) is not int
            or not 0 <= age_count <= population
        ):
            raise ValueError(f"lenses.json: conteggi non validi alla cella {index}")
        if (
            type(density) not in (int, float)
            or not math.isfinite(density)
            or density < 0
            or not math.isclose(
                density,
                population / land_area,
                rel_tol=1e-8,
                abs_tol=1e-6,
            )
        ):
            raise ValueError(f"lenses.json: densità non valida alla cella {index}")
        if population == 0:
            if share is not None:
                raise ValueError(
                    f"lenses.json: quota 65+ senza denominatore alla cella {index}"
                )
        elif (
            type(share) not in (int, float)
            or not 0 <= share <= 1
            or not math.isclose(
                share,
                age_count / population,
                rel_tol=0,
                abs_tol=0.000001,
            )
        ):
            raise ValueError(f"lenses.json: quota 65+ non valida alla cella {index}")


def build_population_lenses(
    *,
    interim_path: Path = DEFAULT_INTERIM,
    grid_path: Path = DEFAULT_POPULATION_GRID,
    boundaries_path: Path = DEFAULT_BOUNDARIES,
    world_path: Path = DEFAULT_WORLD,
    output_path: Path = DEFAULT_OUTPUT,
    report_path: Path = DEFAULT_REPORT,
) -> dict[str, Any]:
    """Create population, density, and age-65+ lenses calibrated per municipality."""
    grid_summary = validate_population_grid(grid_path)
    world_bytes = world_path.read_bytes()
    world = json.loads(world_bytes)
    validate_world(world)
    world_sha256 = hashlib.sha256(world_bytes).hexdigest()
    population_by_municipality, age_65_by_municipality = read_municipal_totals(
        interim_path
    )
    geometries, geometry_repairs = _read_municipality_geometries(boundaries_path)
    if set(geometries) != set(population_by_municipality):
        raise ValueError("codici comunali POSAS e geometrie ISTAT non coincidono")

    population_weights, age_weights, grid_stats = _grid_weights_by_municipality(
        grid_path,
        world,
        geometries,
    )

    grid_data = world["grid"]
    grid = HexGrid(
        radius_km=grid_data["radius_km"],
        cols=grid_data["cols"],
        rows=grid_data["rows"],
    )
    origin_easting = world["origin_m"]["easting"]
    origin_northing = world["origin_m"]["northing"]
    italian_indices = [
        index
        for index, (owner, area) in enumerate(
            zip(world["owner_region"], world["land_area_km2"])
        )
        if owner >= 0 and area > 0
    ]
    hexagons = {
        index: _hexagon(grid, index, origin_easting, origin_northing)
        for index in italian_indices
    }
    hex_codes = list(hexagons)
    hex_tree = STRtree([hexagons[index] for index in hex_codes])

    population_values: list[int | None] = [
        0 if owner >= 0 else None for owner in world["owner_region"]
    ]
    age_values: list[int | None] = [
        0 if owner >= 0 else None for owner in world["owner_region"]
    ]
    population_area_fallbacks = 0
    age_weight_fallbacks = 0

    for code in sorted(population_by_municipality):
        population_total = population_by_municipality[code]
        source_population_weights = population_weights.get(code, {})
        if population_total and not source_population_weights:
            source_population_weights = _area_weights_for_municipality(
                geometries[code],
                hexagons,
                hex_tree,
                hex_codes,
            )
            population_area_fallbacks += 1
        if population_total and not source_population_weights:
            raise ValueError(f"{code}: nessun peso per distribuire la popolazione")

        municipality_population = _allocate_integer(
            population_total,
            source_population_weights,
        )
        for index, value in municipality_population.items():
            population_values[index] = (population_values[index] or 0) + value

        older_total = age_65_by_municipality[code]
        source_age_weights = age_weights.get(code, {})
        if older_total and not any(source_age_weights.values()):
            source_age_weights = source_population_weights
            age_weight_fallbacks += 1
        municipality_older = _allocate_capped(
            older_total,
            source_age_weights,
            municipality_population,
        )
        for index, value in municipality_older.items():
            age_values[index] = (age_values[index] or 0) + value

    if any(
        value is None
        for index, value in enumerate(population_values)
        if world["owner_region"][index] >= 0
    ):
        raise ValueError("valori population mancanti su celle italiane")
    if any(
        value is None
        for index, value in enumerate(age_values)
        if world["owner_region"][index] >= 0
    ):
        raise ValueError("valori 65+ mancanti su celle italiane")

    population_numbers = [int(value) for value in population_values if value is not None]
    age_numbers = [int(value) for value in age_values if value is not None]
    population_total = sum(population_by_municipality.values())
    age_65_plus_total = sum(age_65_by_municipality.values())
    if sum(population_numbers) != population_total:
        raise ValueError("la popolazione sulle celle non conserva i totali comunali")
    if sum(age_numbers) != age_65_plus_total:
        raise ValueError("il totale 65+ sulle celle non conserva i totali comunali")

    density_values: list[float | None] = []
    share_values: list[float | None] = []
    for population, older, area in zip(
        population_values,
        age_values,
        world["land_area_km2"],
    ):
        if population is None or older is None:
            density_values.append(None)
            share_values.append(None)
        elif population == 0:
            density_values.append(0.0)
            share_values.append(None)
        else:
            if area <= 0:
                raise ValueError("cella italiana con area terrestre nulla")
            density_values.append(round(population / area, 6))
            share_values.append(round(older / population, 6))

    italy_indices = [
        index
        for index, owner in enumerate(world["owner_region"])
        if owner >= 0
    ]
    population_domain = _domain_max(
        [float(population_values[index] or 0) for index in italy_indices],
        0.99,
    )
    age_domain = _domain_max(
        [float(age_values[index] or 0) for index in italy_indices],
        0.99,
    )
    density_domain = _domain_max(
        [float(density_values[index] or 0) for index in italy_indices],
        0.95,
    )
    method = (
        "Per ciascun comune, conteggi POSAS 2026 calibrati alle quote del "
        "censimento ISTAT 2021 su celle da 1 km²; ripartizione intera col "
        "metodo dei resti maggiori e pareggio per indice esagonale. I centri "
        "delle celle censuarie sono assegnati al comune e all'esagono; per i "
        "centri fuori confine comunale si usa l'intersezione areale massima."
    )
    source_note = (
        "La griglia 2021 è un profilo spaziale, non una misura della popolazione "
        "2026. I totali comunali 2026 sono conservati; la distribuzione interna "
        "al comune assume che il profilo relativo del 2021 sia ancora informativo."
    )
    lenses = {
        "version": 1,
        "world_sha256": world_sha256,
        "grid": _grid_signature(world),
        "groups": [{"id": "population", "name": "Popolazione"}],
        "build": {
            "population_2026": population_total,
            "age_65_plus_2026": age_65_plus_total,
            "municipalities": len(population_by_municipality),
            "world_italian_area_km2": round(
                sum(world["land_area_km2"]),
                6,
            ),
            "grid_2021": grid_summary,
            "grid_assignment": grid_stats,
            "municipal_area_fallbacks": population_area_fallbacks,
            "age_weight_fallbacks": age_weight_fallbacks,
            "boundary_geometry_repairs": geometry_repairs,
            "integer_allocation": "largest remainder; ties by row-major hex index",
        },
        "lenses": [
            _lens(
                lens_id="population",
                name="Popolazione residente",
                unit="residenti",
                value_format="int",
                domain=[0, population_domain],
                values=population_values,
                sources=POPULATION_SOURCES,
                method=method,
                description="Popolazione residente stimata al 1° gennaio 2026.",
                note=source_note,
            ),
            _lens(
                lens_id="density",
                name="Densità abitativa",
                unit="residenti/km² di territorio italiano",
                value_format="float",
                domain=[0, density_domain],
                values=density_values,
                sources=POPULATION_SOURCES,
                method=(
                    "Popolazione esagonale 2026 divisa per l'area terrestre "
                    "italiana della cella in EPSG:3035."
                ),
                description="Residenti per km² di superficie italiana nella cella.",
                note=(
                    "Il dominio cromatico termina al 95° percentile; valori "
                    "superiori saturano il colore ma restano disponibili nei dati."
                ),
            ),
            _lens(
                lens_id="age_65_plus",
                name="Residenti di 65 anni e oltre",
                unit="residenti",
                value_format="int",
                domain=[0, age_domain],
                values=age_values,
                sources=AGE_65_PLUS_SOURCES,
                method=(
                    "Totali comunali POSAS 2026 per età 65–100 distribuiti "
                    "con il profilo per età 65+ della griglia ISTAT 2021, "
                    "calibrati entro i conteggi population esagonali."
                ),
                description="Residenti di 65 anni e oltre stimati al 1° gennaio 2026.",
                note=source_note,
            ),
            _lens(
                lens_id="percent_over_64",
                name="Quota di residenti di 65 anni e oltre",
                unit="frazione della popolazione",
                value_format="pct",
                domain=[0, 1],
                values=share_values,
                sources=AGE_65_PLUS_SOURCES,
                method=(
                    "Conteggio esagonale 65+ diviso per la popolazione "
                    "esagonale; null dove il denominatore è zero."
                ),
                description="Quota di residenti di 65 anni e oltre.",
                note=source_note,
            ),
        ],
    }
    validate_lenses(lenses, world, world_sha256)
    atomic_write_json(output_path, lenses)
    report = {
        "version": 1,
        "world_sha256": world_sha256,
        "population_2026": population_total,
        "age_65_plus_2026": age_65_plus_total,
        "municipalities": len(population_by_municipality),
        "grid_2021": grid_summary,
        "grid_assignment": grid_stats,
        "municipal_area_fallbacks": population_area_fallbacks,
        "age_weight_fallbacks": age_weight_fallbacks,
        "boundary_geometry_repairs": geometry_repairs,
        "lenses": {
            lens["id"]: {
                "non_null_cells": sum(value is not None for value in lens["values"]),
                "maximum": max(
                    (value for value in lens["values"] if value is not None),
                    default=None,
                ),
            }
            for lens in lenses["lenses"]
        },
    }
    atomic_write_json(report_path, report)
    return report
