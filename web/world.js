const EXPECTED_MUNICIPALITIES = 7896;

export function validateMunicipalitySearchIndex(index) {
  if (
    index?.version !== 1
    || index.source !== "istat_municipal_boundaries_2026"
    || index.vintage !== "2026-01-01"
    || index.location_method !== "representative_point"
    || !/^[a-f0-9]{64}$/.test(index.source_sha256)
    || !Array.isArray(index.features)
    || index.features.length !== EXPECTED_MUNICIPALITIES
  ) {
    throw new Error("Indice di ricerca comunale non conforme al contratto atteso.");
  }
  const seenCodes = new Set();
  for (const municipality of index.features) {
    const [longitude, latitude] = municipality.coordinates ?? [];
    if (
      typeof municipality.code !== "string"
      || !/^\d{6}$/.test(municipality.code)
      || typeof municipality.name !== "string"
      || !municipality.name.trim()
      || typeof municipality.region_code !== "string"
      || !/^\d{2}$/.test(municipality.region_code)
      || !Number.isFinite(longitude)
      || !Number.isFinite(latitude)
      || longitude < -180
      || longitude > 180
      || latitude < -90
      || latitude > 90
      || seenCodes.has(municipality.code)
    ) {
      throw new Error("Indice di ricerca comunale contiene un record non valido.");
    }
    seenCodes.add(municipality.code);
  }
  return index.features;
}

export function enrichHexCollection(hexCollection, world, lensDocument) {
  const expectedCells = world.owner_region.filter((region) => region >= 0).length;
  const gridCellCount = world.grid.cols * world.grid.rows;
  if (
    hexCollection.type !== "FeatureCollection"
    || hexCollection.features.length !== expectedCells
    || lensDocument.grid.cols !== world.grid.cols
    || lensDocument.grid.rows !== world.grid.rows
    || lensDocument.grid.radius_km !== world.grid.radius_km
    || world.cover.length !== gridCellCount
    || world.elevation_m.length !== gridCellCount
    || world.water.length !== gridCellCount
    || lensDocument.lenses.some(
      (metric) => !Array.isArray(metric.values)
        || metric.values.length !== gridCellCount,
    )
  ) {
    throw new Error(
      "Geometrie, world.json e lenses.json non sono allineati. " +
      "Rigenera i dati con `python -m scripts.pipeline all`.",
    );
  }

  const lensValues = new Map(
    lensDocument.lenses.map((metric) => [metric.id, metric.values]),
  );
  const regionByIndex = world.regions;
  const coverNames = new Map(
    world.tables.cover.map((row) => [row.id, row.name]),
  );
  const waterNames = new Map(
    world.tables.water.map((row) => [row.id, row.name]),
  );
  const seen = new Set();

  hexCollection.features.forEach((feature) => {
    const index = feature.properties?.cell_index;
    if (
      !Number.isInteger(index)
      || index < 0
      || index >= world.owner_region.length
      || world.owner_region[index] < 0
      || seen.has(index)
    ) {
      throw new Error("hexes.geojson contiene un indice cella non valido.");
    }
    seen.add(index);
    const regionIndex = world.owner_region[index];
    Object.assign(feature.properties, {
      region_code: regionByIndex[regionIndex].code,
      region_name: regionByIndex[regionIndex].name,
      land_area_km2: world.land_area_km2[index],
      water: world.water[index],
      water_name: waterNames.get(world.water[index]) ?? "sconosciuta",
      elevation_m: world.elevation_m[index],
      cover: world.cover[index],
      cover_name: coverNames.get(world.cover[index]) ?? "sconosciuta",
    });
    for (const [metricId, values] of lensValues) {
      feature.properties[metricId] = values[index];
    }
  });

  if (seen.size !== expectedCells) {
    throw new Error("hexes.geojson non contiene tutte le celle italiane.");
  }
}

export function currentHexMetric(lensId, world, lensDocument) {
  const populationLens = lensDocument.lenses.find(
    (metric) => metric.id === lensId,
  );
  if (populationLens) {
    return { ...populationLens, kind: "continuous" };
  }
  if (lensId === "elevation_m") {
    const values = world.elevation_m.filter(Number.isFinite);
    return {
      id: "elevation_m",
      name: "Quota del terreno",
      unit: "metri sul livello del mare",
      kind: "continuous",
      domain: [Math.min(...values), Math.max(...values)],
      ramp: ["#315c75", "#6ca6a2", "#d9d59b", "#c88952", "#7d4938"],
    };
  }
  if (lensId === "cover") {
    return {
      id: "cover",
      name: "Copertura del suolo",
      kind: "cover",
      categories: world.tables.cover,
    };
  }
  if (lensId === "water") {
    return {
      id: "water",
      name: "Contesto terra/acqua",
      kind: "water",
      categories: world.tables.water,
    };
  }
  throw new RangeError(`Lente esagonale sconosciuta: ${lensId}`);
}
