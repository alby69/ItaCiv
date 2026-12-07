"""Natural Earth land polygons used only for map context."""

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
