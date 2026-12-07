"""Natural Earth physical vectors used for map context."""

from scripts.sources import Source


NATURAL_EARTH_LAND = Source(
    id="natural_earth_land_10m",
    title="Land polygons, 1:10m",
    publisher="Natural Earth",
    homepage="https://www.naturalearthdata.com/downloads/10m-physical-vectors/10m-land/",
    filename="ne_10m_land.zip",
    url="https://naturalearth.s3.amazonaws.com/10m_physical/ne_10m_land.zip",
    description=(
        "Poligoni terrestri Natural Earth 5.1.1, usati per distinguere il "
        "contesto terrestre estero dall'acqua attorno all'Italia."
    ),
    used_for=("classificazione terra/acqua di contesto",),
    vintage="5.1.1",
    license="Pubblico dominio",
)

NATURAL_EARTH_LAKES = Source(
    id="natural_earth_lakes_10m",
    title="Lakes and reservoirs, 1:10m",
    publisher="Natural Earth",
    homepage="https://www.naturalearthdata.com/downloads/10m-physical-vectors/10m-lakes/",
    filename="ne_10m_lakes.zip",
    url="https://naturalearth.s3.amazonaws.com/10m_physical/ne_10m_lakes.zip",
    description=(
        "Poligoni generalizzati di laghi e bacini; release 5.0.0, usati "
        "come contesto cartografico e non come inventario idrografico esaustivo."
    ),
    used_for=("layer cartografico di laghi e bacini",),
    vintage="5.0.0",
    license="Pubblico dominio",
)

NATURAL_EARTH_LAKES_EUROPE = Source(
    id="natural_earth_lakes_europe_10m",
    title="European lakes supplement, 1:10m",
    publisher="Natural Earth",
    homepage="https://www.naturalearthdata.com/downloads/10m-physical-vectors/10m-lakes/",
    filename="ne_10m_lakes_europe.zip",
    url="https://naturalearth.s3.amazonaws.com/10m_physical/ne_10m_lakes_europe.zip",
    description=(
        "Supplemento europeo generalizzato per laghi e bacini, basato sul "
        "database CCM 2.1 (2008); include solo elementi selezionati."
    ),
    used_for=("dettaglio cartografico aggiuntivo dei laghi europei",),
    vintage="5.0.0 / CCM 2.1 (2008)",
    license=(
        "Pubblico dominio secondo i termini Natural Earth; attribuzione "
        "supplementare alla Commissione Europea facoltativa."
    ),
)

NATURAL_EARTH_RIVERS = Source(
    id="natural_earth_rivers_10m",
    title="Rivers and lake centerlines, 1:10m",
    publisher="Natural Earth",
    homepage=(
        "https://www.naturalearthdata.com/downloads/"
        "10m-physical-vectors/10m-rivers-lake-centerlines/"
    ),
    filename="ne_10m_rivers_lake_centerlines.zip",
    url=(
        "https://naturalearth.s3.amazonaws.com/10m_physical/"
        "ne_10m_rivers_lake_centerlines.zip"
    ),
    description=(
        "Linee generalizzate di fiumi e assi di laghi; release 5.0.0, "
        "usate come contesto cartografico, non come reticolo idrografico completo."
    ),
    used_for=("layer cartografico di fiumi e assi lacustri",),
    vintage="5.0.0",
    license="Pubblico dominio",
)

NATURAL_EARTH_RIVERS_EUROPE = Source(
    id="natural_earth_rivers_europe_10m",
    title="European rivers supplement, 1:10m",
    publisher="Natural Earth",
    homepage=(
        "https://www.naturalearthdata.com/downloads/"
        "10m-physical-vectors/10m-rivers-lake-centerlines/"
    ),
    filename="ne_10m_rivers_europe.zip",
    url="https://naturalearth.s3.amazonaws.com/10m_physical/ne_10m_rivers_europe.zip",
    description=(
        "Supplemento europeo generalizzato per fiumi, basato sul database "
        "CCM 2.1 (2008); include solo i corsi principali selezionati."
    ),
    used_for=("dettaglio cartografico aggiuntivo dei fiumi europei",),
    vintage="5.0.0 / CCM 2.1 (2008)",
    license=(
        "Pubblico dominio secondo i termini Natural Earth; attribuzione "
        "supplementare alla Commissione Europea facoltativa."
    ),
)

NATURAL_EARTH_WATER_SOURCES = (
    NATURAL_EARTH_LAKES,
    NATURAL_EARTH_LAKES_EUROPE,
    NATURAL_EARTH_RIVERS,
    NATURAL_EARTH_RIVERS_EUROPE,
)

NATURAL_EARTH_ROADS = Source(
    id="natural_earth_roads_10m",
    title="Major roads, 1:10m",
    publisher="Natural Earth",
    homepage="https://www.naturalearthdata.com/downloads/10m-cultural-vectors/roads/",
    filename="ne_10m_roads.zip",
    url="https://naturalearth.s3.amazonaws.com/10m_cultural/ne_10m_roads.zip",
    description=(
        "Tracciati stradali generalizzati per la cartografia di contesto; "
        "non rappresentano una rete stradale completa o aggiornata in tempo reale."
    ),
    used_for=("layer cartografico facoltativo di strade principali",),
    vintage="5.1.1",
    license="Pubblico dominio",
)

NATURAL_EARTH_RAILROADS = Source(
    id="natural_earth_railroads_10m",
    title="Railroads, 1:10m",
    publisher="Natural Earth",
    homepage=(
        "https://www.naturalearthdata.com/downloads/"
        "10m-cultural-vectors/railroads/"
    ),
    filename="ne_10m_railroads.zip",
    url="https://naturalearth.s3.amazonaws.com/10m_cultural/ne_10m_railroads.zip",
    description=(
        "Tracciati ferroviari generalizzati per la cartografia di contesto; "
        "non rappresentano un inventario completo o aggiornato in tempo reale."
    ),
    used_for=("layer cartografico facoltativo di ferrovie",),
    vintage="5.1.1",
    license="Pubblico dominio",
)

NATURAL_EARTH_TRANSPORT_SOURCES = (
    NATURAL_EARTH_ROADS,
    NATURAL_EARTH_RAILROADS,
)
