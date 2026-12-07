"""ISTAT source metadata and reproducible archive downloads."""

from __future__ import annotations

import io
import urllib.error
import urllib.request
import zipfile
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from scripts.core.io import atomic_write_bytes, sha256_file
from scripts.sources import Source


ROOT = Path(__file__).resolve().parents[2]
RAW_DIR = ROOT / "data/raw"
SOURCES_PATH = ROOT / "data/sources.json"
MANIFEST_PATH = RAW_DIR / "manifest.json"
ISTAT_LICENSE_NOTE = (
    "Da verificare per il singolo file; il sito ISTAT indica in via generale "
    "CC BY 4.0 salvo diversa indicazione: https://www.istat.it/note-legali/"
)


REMOTE_SOURCES = (
    Source(
        id="istat_posas_municipal_2026",
        title="Popolazione residente comunale per età e sesso, stima 2026",
        homepage="https://demo.istat.it/app/?i=POS&l=it",
        filename="POSAS_2026_it_Tutti_i_file.zip",
        url="https://demo.istat.it/data/posas/POSAS_2026_it_Tutti_i_file.zip",
        description=(
            "Stima della popolazione residente per comune, sesso e classi d'età "
            "al 1° gennaio 2026."
        ),
        used_for=("validazione comunale", "lente esagonale population"),
        vintage="2026-01-01",
        license=ISTAT_LICENSE_NOTE,
        publisher="ISTAT",
    ),
    Source(
        id="istat_municipal_boundaries_2026",
        title="Confini amministrativi comunali generalizzati",
        homepage=(
            "https://www.istat.it/statistiche-per-temi/focus/"
            "informazioni-territoriali-e-cartografiche/"
        ),
        filename="Limiti01012026_g.zip",
        url=(
            "https://www.istat.it/storage/cartografia/confini_amministrativi/"
            "generalizzati/2026/Limiti01012026_g.zip"
        ),
        description="Confini comunali ISTAT riferiti al 1° gennaio 2026.",
        used_for=("allineamento codici", "geometrie amministrative"),
        vintage="2026-01-01",
        license=ISTAT_LICENSE_NOTE,
        publisher="ISTAT",
    ),
    Source(
        id="istat_sardinia_code_crosswalk_2026",
        title="Raccordo codici statistici comunali della Sardegna",
        homepage=(
            "https://www.istat.it/classificazione/"
            "codici-dei-comuni-delle-province-e-delle-regioni/"
        ),
        filename="Codici_unita_amministrative_Sardegna.zip",
        url=(
            "https://www.istat.it/wp-content/uploads/2024/09/"
            "Codici-statistici-e-denominazioni-delle-unita-amministrative-"
            "della-Sardegna.zip"
        ),
        description=(
            "Raccordo ufficiale tra i codici comunali sardi precedenti e quelli "
            "validi dal 1° gennaio 2026."
        ),
        used_for=("ricodifica codici POSAS",),
        vintage="2026-01-01",
        license=ISTAT_LICENSE_NOTE,
        publisher="ISTAT",
    ),
)

REGIONAL_SOURCE = {
    "id": "istat_posas_regional_2026",
    "title": "Popolazione residente regionale per età e sesso, stima 2026",
    "publisher": "ISTAT",
    "homepage": "https://demo.istat.it/app/?i=POS&l=it",
    "license": ISTAT_LICENSE_NOTE,
    "description": (
        "Serie regionale POSAS al 1° gennaio 2026, mantenuta come riferimento "
        "indipendente per i controlli di riconciliazione."
    ),
    "used_for": ["controllo dei totali comunali", "MVP regionale"],
    "vintage": "2026-01-01",
    "file": "data/raw/file_POSAS_2026_it_Regioni.csv",
    "url": "https://demo.istat.it/app/?i=POS&l=it",
}


def _timestamp_from_mtime(path: Path) -> str:
    timestamp = datetime.fromtimestamp(path.stat().st_mtime, timezone.utc)
    return timestamp.isoformat(timespec="seconds").replace("+00:00", "Z")


def _validate_zip(path: Path) -> None:
    try:
        with zipfile.ZipFile(path) as archive:
            corrupted_member = archive.testzip()
    except zipfile.BadZipFile as error:
        raise ValueError(f"{path}: archivio ZIP non valido") from error
    if corrupted_member is not None:
        raise ValueError(f"{path}: membro ZIP corrotto: {corrupted_member}")


def _download(source: Source, destination: Path) -> None:
    request = urllib.request.Request(
        source.url,
        headers={"User-Agent": "ItaCiv data pipeline/1.0"},
    )
    try:
        with urllib.request.urlopen(request, timeout=90) as response:
            content = response.read()
    except urllib.error.URLError as error:
        raise RuntimeError(
            f"download fonte non riuscito ({source.id}, {source.url}): {error}"
        ) from error

    try:
        with zipfile.ZipFile(io.BytesIO(content)) as archive:
            corrupted_member = archive.testzip()
    except zipfile.BadZipFile as error:
        raise ValueError(f"il download da {source.url} non è un archivio ZIP") from error
    if corrupted_member is not None:
        raise ValueError(f"archivio scaricato corrotto: {corrupted_member}")
    atomic_write_bytes(destination, content)


def fetch_sources(
    *,
    refresh: bool = False,
    additional_sources: tuple[Source, ...] = (),
) -> dict[str, Any]:
    """Fetch and verify source archives, then write the catalog and local manifest."""
    RAW_DIR.mkdir(parents=True, exist_ok=True)
    file_records: list[dict[str, Any]] = []
    catalog_sources: list[dict[str, Any]] = []

    for source in (*REMOTE_SOURCES, *additional_sources):
        path = RAW_DIR / source.filename
        if refresh or not path.exists():
            _download(source, path)
        else:
            _validate_zip(path)

        record = {
            "file": f"data/raw/{source.filename}",
            "url": source.url,
            "retrieved": _timestamp_from_mtime(path),
            "sha256": sha256_file(path),
            "bytes": path.stat().st_size,
        }
        file_records.append({"source_id": source.id, **record})
        catalog_sources.append(
            {
                "id": source.id,
                "title": source.title,
                "publisher": source.publisher,
                "homepage": source.homepage,
                "license": source.license,
                "description": source.description,
                "used_for": list(source.used_for),
                "vintage": source.vintage,
                "files": [record],
            }
        )

    regional_path = ROOT / REGIONAL_SOURCE["file"]
    if not regional_path.is_file():
        raise FileNotFoundError(f"file regionale di riferimento assente: {regional_path}")
    regional_record = {
        "file": REGIONAL_SOURCE["file"],
        "url": REGIONAL_SOURCE["url"],
        "retrieved": None,
        "sha256": sha256_file(regional_path),
        "bytes": regional_path.stat().st_size,
    }
    catalog_sources.append({**REGIONAL_SOURCE, "files": [regional_record]})
    file_records.append(
        {
            "source_id": REGIONAL_SOURCE["id"],
            **regional_record,
        }
    )

    manifest = {"version": 1, "files": file_records}
    from scripts.core.io import atomic_write_json

    atomic_write_json(MANIFEST_PATH, manifest)
    atomic_write_json(
        SOURCES_PATH,
        {"version": 1, "sources": catalog_sources},
    )
    return manifest
