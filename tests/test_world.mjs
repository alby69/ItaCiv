import assert from "node:assert/strict";
import test from "node:test";

import { currentHexMetric, enrichHexCollection } from "../web/world.js";

function fixture() {
  const world = {
    grid: { cols: 2, rows: 1, radius_km: 5 },
    owner_region: [0, -1],
    regions: [{ code: "01", name: "Piemonte" }],
    land_area_km2: [10, 0],
    cover: [10, 0],
    elevation_m: [100, null],
    water: [0, 1],
    tables: {
      cover: [{ id: 10, name: "Alberi" }],
      water: [{ id: 0, name: "Terra" }, { id: 1, name: "Acqua" }],
    },
  };
  const lenses = {
    grid: { cols: 2, rows: 1, radius_km: 5 },
    lenses: [{ id: "population", name: "Popolazione", values: [20, 0] }],
  };
  const hexes = {
    type: "FeatureCollection",
    features: [{ type: "Feature", properties: { cell_index: 0 } }],
  };
  return { world, lenses, hexes };
}

test("world enrichment joins only matching grid cells and lens values", () => {
  const { world, lenses, hexes } = fixture();
  enrichHexCollection(hexes, world, lenses);
  assert.deepEqual(hexes.features[0].properties, {
    cell_index: 0,
    region_code: "01",
    region_name: "Piemonte",
    land_area_km2: 10,
    water: 0,
    water_name: "Terra",
    elevation_m: 100,
    cover: 10,
    cover_name: "Alberi",
    population: 20,
  });
});

test("world metrics reject unknown lenses and mismatched grid contracts", () => {
  const { world, lenses, hexes } = fixture();
  assert.equal(currentHexMetric("population", world, lenses).kind, "continuous");
  assert.equal(currentHexMetric("cover", world, lenses).kind, "cover");
  assert.throws(
    () => currentHexMetric("unknown", world, lenses),
    RangeError,
  );
  assert.throws(
    () => enrichHexCollection(hexes, world, { ...lenses, grid: { cols: 3 } }),
    /non sono allineati/,
  );
});
