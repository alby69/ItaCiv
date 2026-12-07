"""Source definitions and fetchers for ItaCiv."""
from dataclasses import dataclass


@dataclass(frozen=True)
class Source:
    id: str
    title: str
    homepage: str
    filename: str
    url: str
    description: str
    used_for: tuple[str, ...]
    vintage: str
    license: str
    publisher: str
