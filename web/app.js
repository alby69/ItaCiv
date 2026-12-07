import { HexCanvasMap } from "./hex-canvas.js";
import { parseMapUrlState, writeMapUrlState } from "./map-url-state.js";
import {
  currentHexMetric as resolveHexMetric,
  enrichHexCollection as enrichWorldHexCollection,
  validateMunicipalitySearchIndex,
} from "./world.js";
import { createMapUI, mountMunicipalitySearch } from "./ui.js";

(() => {
  const regionalColors = ["#eff6e8", "#cfe5b4", "#91c47b", "#4d9b66", "#176b4d"];
  const coverColors = {
    0: "#aeb7bd",
    10: "#286b45",
    20: "#8dae4f",
    30: "#c5d85b",
    40: "#e7d36b",
    50: "#c84c4c",
    60: "#c7a77a",
    70: "#f4f6f7",
    80: "#3488c5",
    90: "#5c9d91",
    95: "#376f5e",
    100: "#a0a57b",
  };
  const waterColors = { 0: "#8eaa78", 1: "#4c91c5" };
  const noDataColor = "#aeb7bd";
  const numberFormat = new Intl.NumberFormat("it-IT");
  const decimalFormat = new Intl.NumberFormat("it-IT", {
    maximumFractionDigits: 1,
  });
  const extractionDateFormat = new Intl.DateTimeFormat("it-IT", {
    dateStyle: "medium",
    timeStyle: "short",
    timeZone: "UTC",
  });
  const percentFormat = new Intl.NumberFormat("it-IT", {
    style: "percent",
    maximumFractionDigits: 1,
  });

  const status = document.getElementById("status");
  const viewSelect = document.getElementById("map-view");
  const lens = document.getElementById("lens");
  const hydroToggle = document.getElementById("hydro-visible");
  const transportToggle = document.getElementById("transport-visible");
  const legend = document.getElementById("legend");
  const regionList = document.getElementById("regions");
  const listHeading = document.getElementById("list-heading");
  const selectedPanel = document.getElementById("selected");
  const sourceNote = document.getElementById("source-note");
  const transportAttribution = document.getElementById("transport-attribution");
  const mapElement = document.getElementById("map");
  const hexCanvas = document.getElementById("hex-canvas");
  const mapTooltip = document.getElementById("map-tooltip");
  const municipalitySearchInput = document.getElementById("municipality-search");
  const municipalitySearchResults = document.getElementById("municipality-search-results");
  const municipalitySearchStatus = document.getElementById("municipality-search-status");
  const regionalMetrics = {
    popolazione: {
      label: "Popolazione totale",
      format: (value) => `${numberFormat.format(value)} residenti`,
    },
    densita_ab_km2: {
      label: "Densità abitativa",
      format: (value) => `${decimalFormat.format(value)} ab./km²`,
    },
    percentuale_over_64: {
      label: "Residenti di 65 anni e oltre",
      format: (value) => `${decimalFormat.format(value)}%`,
    },
  };

  let regionalGeojson;
  let hexCollection;
  let hydroCollection;
  let transportCollection;
  let municipalitySearchIndex;
  let world;
  let lensDocument;
  let activeView = "hex";
  let selectedRegionCode = null;
  let selectedRegionFeature = null;
  let selectedCellIndex = null;
  let selectedHexFeature = null;
  let map;
  let mapUI;
  let canvasMap;
  let mapReady = false;
  let restoringUrl = false;
  let pendingUrlState;

  function setStatus(message, isError = false) {
    status.textContent = message;
    status.dataset.error = String(isError);
  }

  function syncUrlState() {
    if (restoringUrl || !lens.value) return;
    writeMapUrlState({
      view: activeView,
      lens: lens.value,
      cell: activeView === "hex" ? selectedCellIndex : null,
      region: activeView === "regions" ? selectedRegionCode : null,
      camera: canvasMap?.getCamera() ?? null,
      hydroVisible: hydroToggle.checked,
      transportVisible: transportToggle.checked,
    });
  }

  function applyUrlState(state) {
    if (!canvasMap || !state) return;
    restoringUrl = true;
    try {
      const targetView = state.view === "regions" && mapReady ? "regions" : "hex";
      viewSelect.value = targetView;
      if (targetView !== activeView) applyView();

      if (selectedRegionCode && mapReady) {
        map.setFeatureState(
          { source: "regions", id: selectedRegionCode },
          { selected: false },
        );
      }
      selectedRegionCode = null;
      selectedRegionFeature = null;
      selectedCellIndex = null;
      selectedHexFeature = null;
      updateCanvasOptions();
      if (targetView === "regions") renderRegions();

      const validLens = [...lens.options].some((option) => option.value === state.lens);
      if (validLens) lens.value = state.lens;
      hydroToggle.checked = state.hydroVisible ?? true;
      transportToggle.checked = state.transportVisible ?? false;
      applyHydroVisibility();
      applyTransportVisibility();
      updateLens();

      if (targetView === "hex") {
        if (state.camera) canvasMap.setCamera(state.camera);
        const selected = state.cell === null
          ? null
          : hexCollection.features.find(
            (feature) => feature.properties.cell_index === state.cell,
          );
        if (selected) selectHex(selected);
        else showNoSelection();
      } else {
        const selected = regionalGeojson.features.find(
          (feature) => feature.properties.codice_regione === state.region,
        );
        if (selected) selectRegion(selected);
        else showNoSelection();
      }
    } finally {
      restoringUrl = false;
    }
  }

  async function fetchJson(path) {
    const response = await fetch(path);
    if (!response.ok) {
      throw new Error(
        `Caricamento di ${path} non riuscito (HTTP ${response.status}). ` +
        "Rigenera i dati con `python -m scripts.pipeline all`.",
      );
    }
    return response.json();
  }

  function validateHydroCollection() {
    const geometryTypes = {
      lake: new Set(["Polygon", "MultiPolygon"]),
      river: new Set(["LineString", "MultiLineString"]),
    };
    if (
      hydroCollection.type !== "FeatureCollection"
      || !Array.isArray(hydroCollection.features)
      || hydroCollection.features.length === 0
      || hydroCollection.features.some((feature) => {
        const kind = feature.properties?.kind;
        return !geometryTypes[kind]?.has(feature.geometry?.type);
      })
    ) {
      throw new Error("Il GeoJSON idrografico non rispetta il contratto atteso.");
    }
  }

  function validateTransportCollection() {
    const geometryTypes = {
      road: new Set(["LineString", "MultiLineString"]),
      rail: new Set(["LineString", "MultiLineString"]),
    };
    if (
      transportCollection.type !== "FeatureCollection"
      || !Array.isArray(transportCollection.features)
      || transportCollection.features.length === 0
      || transportCollection.attribution !== "Natural Earth; dati di pubblico dominio."
      || !Array.isArray(transportCollection.source_files)
      || transportCollection.source_files.length !== 2
      || transportCollection.source_files.some(
        (source) => !source
          || typeof source.retrieved !== "string"
          || !Number.isFinite(Date.parse(source.retrieved)),
      )
      || transportCollection.features.some((feature) => {
        const kind = feature.properties?.kind;
        return !geometryTypes[kind]?.has(feature.geometry?.type);
      })
    ) {
      throw new Error("Il GeoJSON infrastrutturale non rispetta il contratto atteso.");
    }
  }

  function enrichHexCollection() {
    enrichWorldHexCollection(hexCollection, world, lensDocument);
  }

  function currentHexMetric() {
    return resolveHexMetric(lens.value, world, lensDocument);
  }

  function metricOptions() {
    if (activeView === "regions") {
      return Object.entries(regionalMetrics).map(([id, metric]) => ({
        id,
        name: metric.label,
      }));
    }
    return [
      ...lensDocument.lenses.map(({ id, name }) => ({ id, name })),
      { id: "cover", name: "Copertura del suolo · ESA WorldCover" },
      { id: "elevation_m", name: "Quota · Copernicus DEM" },
      { id: "water", name: "Contesto terra/acqua" },
    ];
  }

  function populateMetricSelect(preferredValue) {
    const options = metricOptions();
    lens.replaceChildren();
    options.forEach(({ id, name }) => {
      const option = document.createElement("option");
      option.value = id;
      option.textContent = name;
      lens.append(option);
    });
    lens.value = options.some(({ id }) => id === preferredValue)
      ? preferredValue
      : options[0].id;
  }

  function regionColorExpression(metricId) {
    const values = regionalGeojson.features
      .map((feature) => feature.properties[metricId])
      .sort((a, b) => a - b);
    const expression = ["step", ["get", metricId], regionalColors[0]];
    const breaks = [];
    for (let index = 1; index < regionalColors.length; index += 1) {
      const position = Math.floor((index * (values.length - 1)) / regionalColors.length);
      const threshold = values[position];
      breaks.push(threshold);
      expression.push(threshold, regionalColors[index]);
    }
    return { expression, breaks };
  }

  function formatHexValue(metric, value) {
    if (value === null || value === undefined) return "Dato non disponibile";
    if (metric.id === "cover") {
      return world.tables.cover.find((row) => row.id === value)?.name ?? "sconosciuta";
    }
    if (metric.id === "water") {
      return world.tables.water.find((row) => row.id === value)?.name ?? "sconosciuta";
    }
    if (metric.id === "percent_over_64") return percentFormat.format(value);
    if (metric.id === "density") return `${decimalFormat.format(value)} ab./km²`;
    if (metric.id === "elevation_m") return `${numberFormat.format(value)} m`;
    if (metric.id === "population" || metric.id === "age_65_plus") {
      return `${numberFormat.format(value)} residenti`;
    }
    return numberFormat.format(value);
  }

  function renderLegend() {
    mapUI.renderLegend(activeView, lens.value);
  }

  function renderRegions() {
    mapUI.renderRegions(lens.value, selectedRegionCode, selectRegion);
  }

  function showRegion(feature, coordinates) {
    mapUI.showRegion(feature, lens.value, coordinates);
  }

  function showHex(feature, coordinates) {
    mapUI.showHex(feature, lens.value, coordinates);
  }

  function showPopup(title, detail, coordinates) {
    const popup = document.createElement("div");
    popup.className = "popup";
    const popupTitle = document.createElement("h2");
    popupTitle.className = "popup-title";
    popupTitle.textContent = title;
    const popupDetail = document.createElement("p");
    popupDetail.className = "popup-detail";
    popupDetail.textContent = detail;
    popup.append(popupTitle, popupDetail);
    new maplibregl.Popup({ closeButton: true, offset: 10 })
      .setLngLat(coordinates)
      .setDOMContent(popup)
      .addTo(map);
  }

  function selectRegion(feature, coordinates) {
    const nextCode = feature.properties.codice_regione;
    if (selectedRegionCode && selectedRegionCode !== nextCode) {
      map.setFeatureState(
        { source: "regions", id: selectedRegionCode },
        { selected: false },
      );
    }
    selectedRegionCode = nextCode;
    selectedRegionFeature = feature;
    map.setFeatureState({ source: "regions", id: selectedRegionCode }, {
      selected: true,
    });
    document.querySelectorAll(".region-button").forEach((button) => {
      button.setAttribute(
        "aria-pressed",
        String(button.dataset.code === selectedRegionCode),
      );
    });
    showRegion(feature, coordinates);
    syncUrlState();
  }

  function selectHex(feature) {
    selectedCellIndex = feature.properties.cell_index;
    selectedHexFeature = feature;
    updateCanvasOptions();
    showHex(feature);
    syncUrlState();
  }

  function locateMunicipality(municipality) {
    if (activeView !== "hex") {
      viewSelect.value = "hex";
      applyView();
    }
    const feature = canvasMap.focusCoordinates(municipality.coordinates);
    if (!feature) {
      setStatus(
        `Non è stato possibile localizzare ${municipality.name} nella griglia.`,
        true,
      );
      return;
    }
    setStatus(
      `${municipality.name}, ${municipality.region_name}: punto rappresentativo ` +
      "del comune. I valori mostrati sono quelli dell'esagono selezionato.",
    );
  }

  function showHexTooltip(feature, x, y) {
    if (!feature || activeView !== "hex") {
      mapTooltip.hidden = true;
      return;
    }
    const metric = currentHexMetric();
    mapTooltip.textContent =
      `Esagono ${feature.properties.cell_index} · ${feature.properties.region_name}: ` +
      `${metric.name} ${formatHexValue(metric, feature.properties[metric.id])}`;
    mapTooltip.style.left =
      `${Math.max(12, Math.min(x + 14, hexCanvas.clientWidth - 250))}px`;
    mapTooltip.style.top =
      `${Math.max(12, Math.min(y + 14, hexCanvas.clientHeight - 70))}px`;
    mapTooltip.hidden = false;
  }

  function updateSourceNote() {
    if (activeView === "regions") {
      sourceNote.textContent =
        "Fonte: ISTAT POSAS · popolazione residente al 1° gennaio 2026.";
      return;
    }
    const notes = {
      cover:
        "ESA WorldCover 2021 v200 · © ESA WorldCover project 2021 / Contains " +
        "modified Copernicus Sentinel data (2021) processed by ESA WorldCover " +
        "consortium. CC BY 4.0.",
      elevation_m:
        "Copernicus DEM GLO-90, DSM release 2021 · edifici e vegetazione possono " +
        "influenzare la quota.",
      water:
        "Terra/acqua: contesto Natural Earth 1:10m. Laghi e fiumi sono visibili " +
        "come layer generalizzati, non come inventario esaustivo.",
      population:
        "POSAS 2026 distribuita entro i comuni usando i pesi spaziali ISTAT 2021.",
      density:
        "Stima POSAS 2026 per km² di territorio italiano; la scala cromatica " +
        "satura al 95° percentile.",
      age_65_plus:
        "Stima dei residenti 65+ al 1° gennaio 2026, distribuita su griglia.",
      percent_over_64:
        "Quota stimata di residenti 65+; valori nulli senza popolazione stimata.",
    };
    sourceNote.textContent = notes[lens.value] ?? "";
  }

  function showNoSelection() {
    mapUI.showNoSelection(activeView === "hex");
  }

  function updateLens() {
    if (activeView === "regions") {
      if (!map) return;
      map.setPaintProperty(
        "regions-fill",
        "fill-color",
        regionColorExpression(lens.value).expression,
      );
      renderRegions();
      if (selectedRegionFeature) showRegion(selectedRegionFeature);
    } else {
      updateCanvasOptions();
      if (selectedHexFeature) showHex(selectedHexFeature);
    }
    renderLegend();
    updateSourceNote();
    setStatus(
      activeView === "hex"
        ? `Griglia esagonale · ${currentHexMetric().name}`
        : `Dati regionali ISTAT · ${regionalMetrics[lens.value].label}`,
    );
  }

  function updateCanvasOptions() {
    if (!canvasMap || activeView !== "hex") return;
    canvasMap.setOptions({
      metric: currentHexMetric(),
      selectedIndex: selectedCellIndex,
      hydroVisible: hydroToggle.checked,
      transportVisible: transportToggle.checked,
    });
  }

  function applyView() {
    if (!map) return;
    const nextView = viewSelect.value;
    if (nextView !== activeView) {
      if (selectedRegionCode) {
        map.setFeatureState(
          { source: "regions", id: selectedRegionCode },
          { selected: false },
        );
      }
      selectedRegionCode = null;
      selectedRegionFeature = null;
      selectedCellIndex = null;
      selectedHexFeature = null;
      mapTooltip.hidden = true;
      activeView = nextView;
      showNoSelection();
    }
    populateMetricSelect(activeView === "hex" ? "cover" : "popolazione");
    const isHex = activeView === "hex";
    mapElement.hidden = isHex;
    hexCanvas.hidden = !isHex;
    if (isHex) canvasMap.resize();
    else map.resize();
    map.setLayoutProperty("regions-fill", "visibility", isHex ? "none" : "visible");
    regionList.hidden = isHex;
    listHeading.hidden = isHex;
    renderRegions();
    updateLens();
  }

  function applyHydroVisibility() {
    if (map?.getLayer("hydro-lakes-fill")) {
      const visibility = hydroToggle.checked ? "visible" : "none";
      map.setLayoutProperty("hydro-lakes-fill", "visibility", visibility);
      map.setLayoutProperty("hydro-rivers-line", "visibility", visibility);
    }
    updateCanvasOptions();
  }

  function applyTransportVisibility() {
    if (map?.getLayer("transport-roads-line")) {
      const visibility = transportToggle.checked ? "visible" : "none";
      map.setLayoutProperty("transport-roads-line", "visibility", visibility);
      map.setLayoutProperty("transport-rail-line", "visibility", visibility);
    }
    transportAttribution.hidden = !transportToggle.checked || !transportCollection;
    if (transportToggle.checked && transportCollection) {
      const sourceDates = transportCollection.source_files.map((source) => {
        const date = extractionDateFormat.format(new Date(source.retrieved));
        const kind = source.source_id === "natural_earth_roads_10m"
          ? "strade"
          : "ferrovie";
        return `${kind}: ${date} UTC`;
      });
      transportAttribution.textContent =
        `${transportCollection.attribution} Acquisizione archivi: ` +
        `${sourceDates.join("; ")}. Layer generalizzato, non esaustivo.`;
    }
    updateCanvasOptions();
  }

  async function start() {
    [
      regionalGeojson,
      hexCollection,
      hydroCollection,
      transportCollection,
      world,
      lensDocument,
      municipalitySearchIndex,
    ] = await Promise.all([
      fetchJson("./data/it-pop-2026.geojson"),
      fetchJson("./data/hexes.geojson"),
      fetchJson("./data/hydro.geojson"),
      fetchJson("./data/transport.geojson"),
      fetchJson("./data/world.json"),
      fetchJson("./data/lenses.json"),
      fetchJson("./data/municipality-search.json"),
    ]);
    if (
      regionalGeojson.type !== "FeatureCollection"
      || regionalGeojson.features.length !== 20
    ) {
      throw new Error("Il GeoJSON regionale non contiene le 20 regioni attese.");
    }
    validateHydroCollection();
    validateTransportCollection();
    const regionNames = new Map(
      regionalGeojson.features.map((feature) => [
        String(feature.properties.codice_regione).padStart(2, "0"),
        feature.properties.regione,
      ]),
    );
    const municipalities = validateMunicipalitySearchIndex(municipalitySearchIndex)
      .map((municipality) => ({
        ...municipality,
        region_name: regionNames.get(municipality.region_code) ?? municipality.region_code,
      }));
    enrichHexCollection();
    mapUI = createMapUI({
      legend,
      regionList,
      selectedPanel,
      regionalGeojson,
      regionalMetrics,
      regionalColors,
      numberFormat,
      decimalFormat,
      currentHexMetric,
      formatHexValue,
      openPopup: showPopup,
    });
    populateMetricSelect("cover");
    canvasMap = new HexCanvasMap(hexCanvas, {
      onSelect: (feature) => selectHex(feature),
      onHover: showHexTooltip,
      onCameraChange: syncUrlState,
    });
    mountMunicipalitySearch({
      input: municipalitySearchInput,
      results: municipalitySearchResults,
      status: municipalitySearchStatus,
      municipalities,
      onSelect: locateMunicipality,
    });
    window.itacivDiagnostics = Object.freeze({
      getRendererStats: () => canvasMap?.getPerformanceStats() ?? null,
      benchmarkRenderer: (iterations = 30) =>
        canvasMap?.benchmarkRenderer(iterations) ?? null,
    });
    canvasMap.setData({
      hexes: hexCollection,
      hydro: hydroCollection,
      transport: transportCollection,
    });
    applyTransportVisibility();
    hexCanvas.hidden = false;
    canvasMap.resize();
    updateLens();
    pendingUrlState = parseMapUrlState(window.location.search);
    if (!window.maplibregl) {
      mapElement.hidden = true;
      applyUrlState(pendingUrlState);
      setStatus(
        "Griglia Canvas disponibile; la vista Regioni ISTAT richiede MapLibre.",
        true,
      );
      return;
    }

    map = new maplibregl.Map({
      container: "map",
      style: "https://demotiles.maplibre.org/style.json",
      center: [12.5, 42.5],
      zoom: 4.7,
      attributionControl: true,
    });
    map.addControl(new maplibregl.NavigationControl(), "top-right");
    map.on("error", (event) => {
      if (event.error) setStatus(`Errore mappa: ${event.error.message}`, true);
    });
    map.on("load", () => {
      mapReady = true;
      map.addSource("regions", {
        type: "geojson",
        data: regionalGeojson,
        promoteId: "codice_regione",
      });
      map.addSource("hydro", {
        type: "geojson",
        data: hydroCollection,
      });
      map.addSource("transport", {
        type: "geojson",
        data: transportCollection,
      });
      map.addLayer({
        id: "regions-fill",
        type: "fill",
        source: "regions",
        layout: { visibility: "none" },
        paint: {
          "fill-color": regionColorExpression(lens.value).expression,
          "fill-opacity": 0.82,
          "fill-outline-color": [
            "case",
            ["boolean", ["feature-state", "selected"], false],
            "#13212c",
            "#62727c",
          ],
        },
      });
      map.addLayer({
        id: "regions-outline",
        type: "line",
        source: "regions",
        paint: { "line-color": "#263b48", "line-width": 1.1 },
      });
      map.addLayer({
        id: "hydro-lakes-fill",
        type: "fill",
        source: "hydro",
        filter: ["==", ["get", "kind"], "lake"],
        paint: {
          "fill-color": "#55a8dc",
          "fill-opacity": 0.62,
          "fill-outline-color": "#287da9",
        },
      });
      map.addLayer({
        id: "hydro-rivers-line",
        type: "line",
        source: "hydro",
        filter: ["==", ["get", "kind"], "river"],
        paint: {
          "line-color": "#176f9f",
          "line-width": ["interpolate", ["linear"], ["zoom"], 4, 0.65, 8, 1.8],
          "line-opacity": 0.9,
        },
      });
      applyHydroVisibility();
      map.addLayer({
        id: "transport-roads-line",
        type: "line",
        source: "transport",
        filter: ["==", ["get", "kind"], "road"],
        layout: { visibility: "none" },
        paint: {
          "line-color": "#bd653a",
          "line-width": ["interpolate", ["linear"], ["zoom"], 4, 0.4, 8, 1.2],
          "line-opacity": 0.82,
        },
      });
      map.addLayer({
        id: "transport-rail-line",
        type: "line",
        source: "transport",
        filter: ["==", ["get", "kind"], "rail"],
        layout: {
          visibility: "none",
          "line-cap": "butt",
        },
        paint: {
          "line-color": "#4b4555",
          "line-width": ["interpolate", ["linear"], ["zoom"], 4, 0.45, 8, 1.2],
          "line-dasharray": [2, 1.4],
          "line-opacity": 0.86,
        },
      });
      applyTransportVisibility();
      viewSelect.querySelector('option[value="regions"]').disabled = false;
      map.fitBounds([[6.2, 35.3], [19.1, 47.4]], {
        padding: 22,
        duration: 0,
      });
      map.on("mousemove", "regions-fill", () => {
        map.getCanvas().style.cursor = "pointer";
      });
      map.on("mouseleave", "regions-fill", () => {
        map.getCanvas().style.cursor = "";
      });
      map.on("click", "regions-fill", (event) => {
        const feature = event.features?.[0];
        if (feature) selectRegion(feature, event.lngLat);
      });
      applyUrlState(pendingUrlState);
    });
  }

  viewSelect.addEventListener("change", () => {
    applyView();
    syncUrlState();
  });
  lens.addEventListener("change", () => {
    updateLens();
    syncUrlState();
  });
  hydroToggle.addEventListener("change", () => {
    applyHydroVisibility();
    syncUrlState();
  });
  transportToggle.addEventListener("change", () => {
    applyTransportVisibility();
    syncUrlState();
  });
  window.addEventListener("popstate", () => {
    pendingUrlState = parseMapUrlState(window.location.search);
    applyUrlState(pendingUrlState);
  });
  start().catch((error) => {
    setStatus(error.message, true);
    console.error(error);
  });
})();
