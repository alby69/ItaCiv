#!/usr/bin/env python3
"""Command-line entry point for the ItaCiv data pipeline."""

from __future__ import annotations

import argparse
import json
import zipfile
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

import shapefile

from scripts.build.municipal_population import (
    DEFAULT_OUTPUT as DEFAULT_INTERIM,
    build_interim_population,
    validate_interim_population,
)
from scripts.build.world import (
    DEFAULT_RESOLUTION_REPORT,
    DEFAULT_WORLD,
    build_world,
    validate_world,
)
from scripts.build.hex_geojson import (
    DEFAULT_OUTPUT as DEFAULT_HEX_GEOJSON,
    build_hex_geojson,
    validate_hex_collection,
)
from scripts.build.hydro import (
    DEFAULT_OUTPUT as DEFAULT_HYDRO,
    build_hydro_geojson,
    validate_hydro_collection,
)
from scripts.build.geographic_qa import validate_geographic_landmarks
from scripts.build.transport import (
    DEFAULT_OUTPUT as DEFAULT_TRANSPORT,
    build_transport_geojson,
    read_transport_source_files,
    validate_transport_collection,
)
from scripts.build.municipality_search import (
    DEFAULT_OUTPUT as DEFAULT_MUNICIPALITY_SEARCH,
    build_municipality_search_index,
    validate_municipality_search_index,
)
from scripts.build.population_lenses import (
    DEFAULT_OUTPUT as DEFAULT_LENSES,
    DEFAULT_REPORT as DEFAULT_LENSES_REPORT,
    build_population_lenses,
    read_municipal_totals,
    validate_lenses,
)
from scripts.build_population_geojson import (
    DEFAULT_BOUNDARIES,
    DEFAULT_CSV,
    DEFAULT_OUTPUT as DEFAULT_GEOJSON,
    build_feature_collection,
    download_boundaries,
    load_population_csv,
)
from scripts.check_municipal_population import ValidationReport
from scripts.core.io import atomic_write_bytes, atomic_write_json, sha256_file
from scripts.sources.istat import (
    MANIFEST_PATH,
    RAW_DIR,
    REGIONAL_SOURCE,
    REMOTE_SOURCES,
    ROOT,
    fetch_sources,
)
from scripts.sources.natural_earth import (
    NATURAL_EARTH_LAND,
    NATURAL_EARTH_TRANSPORT_SOURCES,
    NATURAL_EARTH_WATER_SOURCES,
)
from scripts.sources.copernicus_dem import (
    COPERNICUS_DEM_GLO90,
    DEFAULT_TILE_DIR as DEFAULT_DEM_TILE_DIR,
    fetch_copernicus_dem,
)
from scripts.sources.esa_worldcover import (
    DEFAULT_GRID_PATH as DEFAULT_WORLDCOVER_GRID,
    ESA_WORLDCOVER,
    fetch_esa_worldcover_grid,
    worldcover_tile_url,
)
from scripts.sources.istat_population_grid import (
    DEFAULT_GRID as DEFAULT_POPULATION_GRID,
    ISTAT_POPULATION_GRID,
    fetch_population_grid,
    validate_population_grid,
)


DEFAULT_REPORT = ROOT / "data/interim/population_validation_2026.json"
WEB_DIR = ROOT / "web"


def _report_json(report: ValidationReport) -> dict[str, Any]:
    return {
        "version": 1,
        "source": "istat_posas_municipal_2026",
        "vintage": "2026-01-01",
        "municipalities": report.municipality_count,
        "records": report.source_record_count,
        "crosswalked_municipalities": report.crosswalked_municipality_count,
        "national_population": report.national_population,
        "regional_population": {
            f"{code:02d}": population
            for code, population in sorted(report.regional_population.items())
        },
        "method": "codici ISTAT e raccordo ufficiale Sardegna; nessuna distribuzione spaziale",
    }


def _print_report(
    report: ValidationReport, *, include_crosswalk_count: bool = True
) -> None:
    crosswalk_summary = (
        f"{report.crosswalked_municipality_count:,} codici raccordati; "
        if include_crosswalk_count
        else ""
    )
    print(
        f"OK: {report.municipality_count:,} comuni, "
        f"{report.source_record_count:,} record, "
        f"{crosswalk_summary}popolazione {report.national_population:,}.".replace(",", ".")
    )


def _check_manifest() -> None:
    if not MANIFEST_PATH.is_file():
        raise ValueError("manifest download assente: eseguire prima `pipeline.py fetch`")
    manifest = json.loads(MANIFEST_PATH.read_text(encoding="utf-8"))
    if manifest.get("version") != 1 or not isinstance(manifest.get("files"), list):
        raise ValueError(f"{MANIFEST_PATH}: formato manifest non valido")
    for record in manifest["files"]:
        path = ROOT / record["file"]
        if not path.is_file():
            raise ValueError(f"file del manifest mancante: {path}")
        if path.stat().st_size != record["bytes"] or sha256_file(path) != record["sha256"]:
            raise ValueError(f"hash o dimensione discordante per {path}")


def command_list() -> None:
    print("Fonti configurate:")
    for source in (
        *REMOTE_SOURCES,
        NATURAL_EARTH_LAND,
        *NATURAL_EARTH_WATER_SOURCES,
        *NATURAL_EARTH_TRANSPORT_SOURCES,
    ):
        path = RAW_DIR / source.filename
        state = "presente" if path.is_file() else "da scaricare"
        print(f"- {source.id}: {source.filename} ({state})")
    regional_path = ROOT / REGIONAL_SOURCE["file"]
    print(
        f"- {REGIONAL_SOURCE['id']}: {regional_path.relative_to(ROOT)} "
        f"({'presente' if regional_path.is_file() else 'mancante'})"
    )
    print(
        f"- {ISTAT_POPULATION_GRID.id}: "
        f"{DEFAULT_POPULATION_GRID.relative_to(ROOT)} "
        f"({'presente' if DEFAULT_POPULATION_GRID.is_file() else 'da scaricare'})"
    )
    dem_tiles = (
        len(list(DEFAULT_DEM_TILE_DIR.glob("*.tif")))
        if DEFAULT_DEM_TILE_DIR.is_dir()
        else 0
    )
    print(f"- {COPERNICUS_DEM_GLO90.id}: {dem_tiles} tile in cache locale")
    print(
        f"- {ESA_WORLDCOVER.id}: "
        f"{DEFAULT_WORLDCOVER_GRID.relative_to(ROOT)} "
        f"({'presente' if DEFAULT_WORLDCOVER_GRID.is_file() else 'da scaricare'})"
    )


def command_fetch(*, refresh: bool = False) -> None:
    catalog_path = ROOT / "data/sources.json"
    previous_worldcover_assets: list[dict[str, str]] = []
    if catalog_path.is_file():
        previous_catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
        previous_source = next(
            (
                source
                for source in previous_catalog.get("sources", [])
                if source.get("id") == ESA_WORLDCOVER.id
            ),
            {},
        )
        assets = previous_source.get("remote_assets", [])
        if not isinstance(assets, list) or any(
            not isinstance(asset, dict)
            or not isinstance(asset.get("tile"), str)
            or not isinstance(asset.get("url"), str)
            for asset in assets
        ):
            raise ValueError("remote_assets ESA WorldCover non validi nel catalogo")
        previous_worldcover_assets = [
            {"tile": asset["tile"], "url": asset["url"]} for asset in assets
        ]

    manifest = fetch_sources(
        refresh=refresh,
        additional_sources=(
            NATURAL_EARTH_LAND,
            *NATURAL_EARTH_WATER_SOURCES,
            *NATURAL_EARTH_TRANSPORT_SOURCES,
        ),
    )
    grid_provenance = fetch_population_grid(refresh=refresh)
    grid_summary = grid_provenance.pop("summary")
    file_record = {
        key: grid_provenance[key]
        for key in ("file", "url", "retrieved", "sha256", "bytes")
    }

    manifest["files"].append(
        {"source_id": ISTAT_POPULATION_GRID.id, **file_record}
    )
    catalog = json.loads((ROOT / "data/sources.json").read_text(encoding="utf-8"))
    catalog["sources"].append(
        {
            "id": ISTAT_POPULATION_GRID.id,
            "title": ISTAT_POPULATION_GRID.title,
            "publisher": ISTAT_POPULATION_GRID.publisher,
            "homepage": ISTAT_POPULATION_GRID.homepage,
            "license": ISTAT_POPULATION_GRID.license,
            "description": ISTAT_POPULATION_GRID.description,
            "used_for": list(ISTAT_POPULATION_GRID.used_for),
            "vintage": ISTAT_POPULATION_GRID.vintage,
            "files": [file_record],
        }
    )

    dem_provenance = fetch_copernicus_dem(refresh=refresh)
    dem_file_records = dem_provenance["files"]
    manifest["files"].extend(
        {
            "source_id": COPERNICUS_DEM_GLO90.id,
            **dem_record,
        }
        for dem_record in dem_file_records
    )
    catalog["sources"].append(
        {
            "id": COPERNICUS_DEM_GLO90.id,
            "title": COPERNICUS_DEM_GLO90.title,
            "publisher": COPERNICUS_DEM_GLO90.publisher,
            "homepage": COPERNICUS_DEM_GLO90.homepage,
            "license": COPERNICUS_DEM_GLO90.license,
            "description": COPERNICUS_DEM_GLO90.description,
            "used_for": list(COPERNICUS_DEM_GLO90.used_for),
            "vintage": COPERNICUS_DEM_GLO90.vintage,
            "files": dem_file_records,
        }
    )

    worldcover_provenance = fetch_esa_worldcover_grid(refresh=refresh)
    worldcover_file_record = worldcover_provenance["file"]
    manifest["files"].append(
        {"source_id": ESA_WORLDCOVER.id, **worldcover_file_record}
    )
    catalog["sources"].append(
        {
            "id": ESA_WORLDCOVER.id,
            "title": ESA_WORLDCOVER.title,
            "publisher": ESA_WORLDCOVER.publisher,
            "homepage": ESA_WORLDCOVER.homepage,
            "license": ESA_WORLDCOVER.license,
            "description": ESA_WORLDCOVER.description,
            "used_for": list(ESA_WORLDCOVER.used_for),
            "vintage": ESA_WORLDCOVER.vintage,
            "files": [worldcover_file_record],
            "remote_assets": previous_worldcover_assets,
        }
    )

    atomic_write_json(MANIFEST_PATH, manifest)
    atomic_write_json(ROOT / "data/sources.json", catalog)

    print(f"Scaricati/verificati {len(manifest['files'])} file.")
    print(f"Copernicus DEM GLO-90: {dem_provenance['tiles']} tile verificati.")
    print(
        "ESA WorldCover: griglia tile verificata "
        f"({worldcover_provenance['tiles_in_grid']} tile; COG letti via HTTP Range)."
    )
    print(
        "Griglia ISTAT 2021: "
        f"{grid_summary['records']:,} celle popolate, "
        f"{grid_summary['population_2021']:,} residenti."
    )
    print(f"Catalogo aggiornato: {ROOT / 'data/sources.json'}")
    print(f"Manifest locale: {MANIFEST_PATH}")


def command_process() -> None:
    report = build_interim_population()
    atomic_write_json(DEFAULT_REPORT, _report_json(report))
    _print_report(report)
    print(f"Interim canonico: {DEFAULT_INTERIM}")


def command_build() -> None:
    regions = load_population_csv(DEFAULT_CSV)
    boundaries = download_boundaries(DEFAULT_BOUNDARIES)
    collection = build_feature_collection(regions, boundaries)
    content = json.dumps(
        collection,
        ensure_ascii=False,
        separators=(",", ":"),
        allow_nan=False,
    ).encode("utf-8") + b"\n"
    atomic_write_bytes(DEFAULT_GEOJSON, content)
    print(f"GeoJSON regionale generato: {DEFAULT_GEOJSON}")


def command_world() -> None:
    report = build_world()
    selected = next(
        resolution
        for resolution in report["resolutions"]
        if resolution["radius_km"] == report["selected_radius_km"]
    )
    catalog_path = ROOT / "data/sources.json"
    catalog = json.loads(catalog_path.read_text(encoding="utf-8"))
    worldcover_source = next(
        (
            source
            for source in catalog["sources"]
            if source.get("id") == ESA_WORLDCOVER.id
        ),
        None,
    )
    if worldcover_source is None:
        raise ValueError(
            "fonte ESA WorldCover assente dal catalogo: eseguire prima `fetch`"
        )
    worldcover_source["remote_assets"] = [
        {"tile": tile, "url": worldcover_tile_url(tile)}
        for tile in selected["cover_tiles"]
    ]
    atomic_write_json(catalog_path, catalog)

    print(f"Mondo esagonale generato: {DEFAULT_WORLD}")
    print(f"Confronto risoluzioni: {DEFAULT_RESOLUTION_REPORT}")
    print(f"Raggio selezionato: {report['selected_radius_km']:g} km")
    for resolution in report["resolutions"]:
        print(
            f"- r={resolution['radius_km']:g} km: "
            f"{resolution['cols']} × {resolution['rows']} celle, "
            f"{resolution['italian_cells']:,} celle italiane, "
            f"{resolution['json_bytes']:,} byte JSON."
        )
    print(
        "Elevazione GLO-90: "
        f"{selected['elevation_sampled_cells']:,}/"
        f"{selected['italian_cells']:,} celle italiane; "
        f"{selected['elevation_fallback_cells']:,} punti rappresentativi "
        "di fallback."
    )
    print(
        "Copertura ESA WorldCover: "
        f"{selected['cover_sampled_cells']:,}/"
        f"{selected['italian_cells']:,} celle italiane, "
        f"{len(selected['cover_tiles'])} tile COG letti."
    )


def command_lenses() -> None:
    report = build_population_lenses()
    hex_cells = build_hex_geojson()
    print(f"Lenti esagonali generate: {DEFAULT_LENSES}")
    print(
        f"Geometrie esagonali WGS84 generate: {hex_cells:,} celle "
        f"({DEFAULT_HEX_GEOJSON})."
    )
    print(
        f"Popolazione 2026: {report['population_2026']:,}; "
        f"65+: {report['age_65_plus_2026']:,}.".replace(",", ".")
    )
    assignment = report["grid_assignment"]
    print(
        "Pesi 2021: "
        f"{assignment['assigned_grid_cells']:,} celle assegnate, "
        f"{assignment['area_assigned_grid_cells']:,} assegnate al comune per "
        "intersezione, "
        f"{assignment['area_assigned_hex_cells']:,} all'esagono per intersezione; "
        f"{assignment['unassigned_grid_cells']:,} celle non assegnate "
        f"({assignment['unassigned_grid_population']:,} residenti 2021 nei pesi)."
    )
    print(
        f"Fallback: {report['municipal_area_fallbacks']} comuni per area, "
        f"{report['age_weight_fallbacks']} profili 65+ basati sui pesi totali."
    )
    print(f"Report: {DEFAULT_LENSES_REPORT}")


def command_hydro() -> None:
    report = build_hydro_geojson()
    print(
        f"Layer idrografico generato: {DEFAULT_HYDRO} "
        f"({report['features']:,} elementi; "
        f"{report['lakes']:,} laghi/bacini, {report['rivers']:,} fiumi; "
        f"{report['bytes']:,} byte).".replace(",", ".")
    )


def command_transport() -> None:
    report = build_transport_geojson()
    print(
        f"Layer stradale/ferroviario generato: {DEFAULT_TRANSPORT} "
        f"({report['features']:,} elementi; {report['roads']:,} strade, "
        f"{report['rail']:,} ferrovie; {report['bytes']:,} byte).".replace(",", ".")
    )


def command_search() -> None:
    index = build_municipality_search_index()
    print(
        f"Indice di ricerca comunale generato: {DEFAULT_MUNICIPALITY_SEARCH} "
        f"({len(index['features']):,} comuni)."
    )


def command_check() -> None:
    _check_manifest()
    if not DEFAULT_INTERIM.is_file():
        raise ValueError("interim comunale assente: eseguire prima `pipeline.py process`")
    report = validate_interim_population(DEFAULT_INTERIM)
    if not DEFAULT_GEOJSON.is_file():
        raise ValueError("GeoJSON regionale assente: eseguire prima `pipeline.py build`")
    if not DEFAULT_WORLD.is_file():
        raise ValueError("world.json assente: eseguire prima `pipeline.py world`")
    if not DEFAULT_LENSES.is_file():
        raise ValueError("lenses.json assente: eseguire prima `pipeline.py lenses`")
    if not DEFAULT_HEX_GEOJSON.is_file():
        raise ValueError(
            "hexes.geojson assente: eseguire prima `pipeline.py lenses`"
        )
    if not DEFAULT_HYDRO.is_file():
        raise ValueError("hydro.geojson assente: eseguire prima `pipeline.py hydro`")
    if not DEFAULT_TRANSPORT.is_file():
        raise ValueError(
            "transport.geojson assente: eseguire prima `pipeline.py transport`"
        )
    if not DEFAULT_MUNICIPALITY_SEARCH.is_file():
        raise ValueError(
            "indice ricerca comunale assente: eseguire prima `pipeline.py search`"
        )

    collection = json.loads(DEFAULT_GEOJSON.read_text(encoding="utf-8"))
    world = json.loads(DEFAULT_WORLD.read_text(encoding="utf-8"))
    lenses = json.loads(DEFAULT_LENSES.read_text(encoding="utf-8"))
    hex_collection = json.loads(DEFAULT_HEX_GEOJSON.read_text(encoding="utf-8"))
    hydro_collection = json.loads(DEFAULT_HYDRO.read_text(encoding="utf-8"))
    transport_collection = json.loads(DEFAULT_TRANSPORT.read_text(encoding="utf-8"))
    validate_world(world)
    geographic_qa = validate_geographic_landmarks(world)
    validate_population_grid(DEFAULT_POPULATION_GRID)
    world_sha256 = sha256_file(DEFAULT_WORLD)
    validate_lenses(lenses, world, world_sha256)
    validate_hex_collection(hex_collection, world, world_sha256)
    validate_hydro_collection(
        hydro_collection,
        sha256_file(DEFAULT_HEX_GEOJSON),
    )
    validate_transport_collection(
        transport_collection,
        sha256_file(DEFAULT_HEX_GEOJSON),
        read_transport_source_files(),
    )
    municipality_search = validate_municipality_search_index()
    features = collection.get("features", [])
    regional_data = load_population_csv(DEFAULT_CSV)
    expected_population = sum(row["total"][2] for row in regional_data.values())
    actual_population = sum(
        feature["properties"]["popolazione"] for feature in features
    )
    if len(features) != len(regional_data) or actual_population != expected_population:
        raise ValueError("GeoJSON regionale non riconciliato con il CSV ISTAT")
    if report.national_population != expected_population:
        raise ValueError("interim comunale non riconciliato con la popolazione regionale")
    municipal_population, municipal_age_65_plus = read_municipal_totals(
        DEFAULT_INTERIM
    )
    if (
        sum(municipal_population.values()) != expected_population
        or lenses["build"]["population_2026"] != expected_population
        or lenses["build"]["age_65_plus_2026"]
        != sum(municipal_age_65_plus.values())
    ):
        raise ValueError("lenses.json non riconciliato con i totali POSAS comunali")
    _print_report(report, include_crosswalk_count=False)
    print(
        "OK: manifest, interim, GeoJSON regionale, world.json, lenti esagonali "
        "e geometrie/layer cartografici per la mappa verificati; "
        f"indice di ricerca per {len(municipality_search['features']):,} comuni valido."
    )
    print(
        "QA geografico: "
        f"{geographic_qa['island']} isole, "
        f"{geographic_qa['coast']} costa parziale, "
        f"{geographic_qa['lagoon']} laguna, "
        f"{geographic_qa['mountain']} rilievi campione."
    )


def command_all(*, refresh: bool = False) -> None:
    command_fetch(refresh=refresh)
    command_process()
    command_build()
    command_world()
    command_lenses()
    command_hydro()
    command_transport()
    command_search()
    command_check()


def command_serve(host: str, port: int) -> None:
    handler = partial(SimpleHTTPRequestHandler, directory=str(WEB_DIR))
    server = ThreadingHTTPServer((host, port), handler)
    print(f"Mappa disponibile su http://{host}:{port}")
    try:
        server.serve_forever()
    finally:
        server.server_close()


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    subparsers = parser.add_subparsers(dest="command", required=True)
    subparsers.add_parser("list", help="elenca le fonti e lo stato della cache")
    fetch_parser = subparsers.add_parser(
        "fetch",
        help="scarica/verifica gli archivi ISTAT, Natural Earth e la griglia 2021",
    )
    fetch_parser.add_argument("--refresh", action="store_true", help="riscarica gli archivi")
    subparsers.add_parser("process", help="valida e normalizza i dati comunali")
    subparsers.add_parser("build", help="genera la mappa regionale esistente")
    subparsers.add_parser("world", help="genera e confronta la griglia esagonale")
    subparsers.add_parser("lenses", help="genera le lenti di popolazione esagonali")
    subparsers.add_parser("hydro", help="genera i layer Natural Earth di laghi e fiumi")
    subparsers.add_parser(
        "transport",
        help="genera i layer Natural Earth di strade principali e ferrovie",
    )
    subparsers.add_parser(
        "search",
        help="genera l'indice di ricerca basato sui confini ISTAT comunali",
    )
    subparsers.add_parser("check", help="verifica manifest e output della pipeline")
    all_parser = subparsers.add_parser(
        "all",
        help=(
            "esegue fetch, process, build, world, lenses, hydro, transport, "
            "search e check"
        ),
    )
    all_parser.add_argument("--refresh", action="store_true", help="riscarica gli archivi")
    serve_parser = subparsers.add_parser("serve", help="serve la mappa web in locale")
    serve_parser.add_argument("--host", default="127.0.0.1")
    serve_parser.add_argument("--port", type=int, default=8000)
    args = parser.parse_args()

    try:
        if args.command == "list":
            command_list()
        elif args.command == "fetch":
            command_fetch(refresh=args.refresh)
        elif args.command == "process":
            command_process()
        elif args.command == "build":
            command_build()
        elif args.command == "world":
            command_world()
        elif args.command == "lenses":
            command_lenses()
        elif args.command == "hydro":
            command_hydro()
        elif args.command == "transport":
            command_transport()
        elif args.command == "search":
            command_search()
        elif args.command == "check":
            command_check()
        elif args.command == "all":
            command_all(refresh=args.refresh)
        else:
            command_serve(args.host, args.port)
    except (
        OSError,
        ValueError,
        RuntimeError,
        zipfile.BadZipFile,
        shapefile.ShapefileException,
    ) as error:
        parser.error(str(error))


if __name__ == "__main__":
    main()
