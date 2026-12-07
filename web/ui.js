export function normalizeSearchText(value) {
  return value
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .toLocaleLowerCase("it")
    .trim();
}

export function searchMunicipalities(municipalities, query, limit = 8) {
  if (!Number.isInteger(limit) || limit < 1) {
    throw new RangeError("Il limite dei risultati deve essere un intero positivo.");
  }
  const normalizedQuery = normalizeSearchText(query);
  if (normalizedQuery.length < 2) return [];
  return municipalities
    .map((municipality) => {
      const name = normalizeSearchText(municipality.name);
      const code = municipality.code;
      const rank = name === normalizedQuery || code === normalizedQuery
        ? 0
        : name.startsWith(normalizedQuery) || code.startsWith(normalizedQuery)
          ? 1
          : name.includes(normalizedQuery)
            ? 2
            : null;
      return rank === null ? null : { municipality, rank, name };
    })
    .filter(Boolean)
    .sort((left, right) =>
      left.rank - right.rank
      || left.name.localeCompare(right.name, "it")
      || left.municipality.code.localeCompare(right.municipality.code),
    )
    .slice(0, limit)
    .map(({ municipality }) => municipality);
}

export function mountMunicipalitySearch({
  input,
  results,
  status,
  municipalities,
  onSelect,
}) {
  let visibleResults = [];

  function clearResults() {
    visibleResults = [];
    results.replaceChildren();
    results.hidden = true;
  }

  function select(municipality) {
    clearResults();
    input.value = municipality.name;
    status.textContent =
      `${municipality.name}, ${municipality.region_name}: punto comunale localizzato.`;
    onSelect(municipality);
  }

  function renderResults() {
    clearResults();
    const query = input.value.trim();
    if (query.length < 2) {
      status.textContent = query
        ? "Inserisci almeno due caratteri per cercare."
        : "";
      return;
    }

    const matches = searchMunicipalities(municipalities, query, 9);
    const hasMore = matches.length > 8;
    visibleResults = matches.slice(0, 8);
    if (visibleResults.length === 0) {
      status.textContent = "Nessun comune trovato.";
      return;
    }

    status.textContent = hasMore
      ? "Mostrati i primi 8 risultati; affina la ricerca."
      : `${visibleResults.length} comuni trovati.`;
    results.hidden = false;
    visibleResults.forEach((municipality) => {
      const item = document.createElement("li");
      const button = document.createElement("button");
      button.type = "button";
      button.className = "municipality-result";
      button.textContent = `${municipality.name} · ${municipality.region_name}`;
      button.addEventListener("click", () => select(municipality));
      item.append(button);
      results.append(item);
    });
  }

  input.addEventListener("input", renderResults);
  input.addEventListener("keydown", (event) => {
    if (event.key === "Escape") {
      clearResults();
      status.textContent = "";
      return;
    }
    if (event.key !== "Enter") return;
    if (visibleResults.length === 1) {
      event.preventDefault();
      select(visibleResults[0]);
    }
  });
}

export function createMapUI({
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
    openPopup,
  }) {
    function renderDiscreteLegend(metric) {
      const coverColors = {
        0: "#aeb7bd",
        10: "#286b45",
        20: "#8dae4e",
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
      const colors = metric.kind === "cover" ? coverColors : waterColors;
      legend.replaceChildren();
      metric.categories.forEach((category) => {
        const row = document.createElement("div");
        row.className = "legend-row";
        const swatch = document.createElement("span");
        swatch.className = "legend-swatch";
        swatch.style.backgroundColor = colors[category.id] ?? "#aeb7bd";
        const label = document.createElement("span");
        label.textContent = category.name;
        row.append(swatch, label);
        legend.append(row);
      });
    }

    function renderContinuousLegend(metric) {
      legend.replaceChildren();
      const gradient = document.createElement("div");
      gradient.className = "legend-gradient";
      gradient.style.background = `linear-gradient(90deg, ${metric.ramp.join(", ")})`;
      const range = document.createElement("div");
      range.className = "legend-range";
      const lower = document.createElement("span");
      lower.textContent = formatHexValue(metric, metric.domain[0]);
      const upper = document.createElement("span");
      upper.textContent = formatHexValue(metric, metric.domain[1]);
      range.append(lower, upper);
      legend.append(gradient, range);
    }

    function regionBreaks(metricId) {
      const values = regionalGeojson.features
        .map((feature) => feature.properties[metricId])
        .sort((left, right) => left - right);
      return Array.from({ length: regionalColors.length - 1 }, (_, index) => {
        const position = Math.floor(
          ((index + 1) * (values.length - 1)) / regionalColors.length,
        );
        return values[position];
      });
    }

    function renderRegionLegend(metricId) {
      const breaks = regionBreaks(metricId);
      legend.replaceChildren();
      regionalColors.forEach((color, index) => {
        const row = document.createElement("div");
        row.className = "legend-row";
        const swatch = document.createElement("span");
        swatch.className = "legend-swatch";
        swatch.style.backgroundColor = color;
        const label = document.createElement("span");
        if (index === 0) {
          label.textContent = `≤ ${numberFormat.format(breaks[0] ?? 0)}`;
        } else if (index === regionalColors.length - 1) {
          label.textContent = `> ${numberFormat.format(breaks[index - 1])}`;
        } else {
          label.textContent =
            `${numberFormat.format(breaks[index - 1])} – ` +
            `${numberFormat.format(breaks[index])}`;
        }
        row.append(swatch, label);
        legend.append(row);
      });
    }

    function renderLegend(view, metricId) {
      if (view === "regions") {
        renderRegionLegend(metricId);
        return;
      }
      const metric = currentHexMetric(metricId);
      if (metric.kind === "continuous") renderContinuousLegend(metric);
      else renderDiscreteLegend(metric);
    }

    function renderRegions(metricId, selectedCode, onSelect) {
      const sorted = [...regionalGeojson.features].sort(
        (a, b) => b.properties[metricId] - a.properties[metricId],
      );
      regionList.replaceChildren();
      sorted.forEach((feature) => {
        const item = document.createElement("li");
        const button = document.createElement("button");
        button.className = "region-button";
        button.type = "button";
        button.dataset.code = feature.properties.codice_regione;
        button.setAttribute(
          "aria-pressed",
          String(button.dataset.code === selectedCode),
        );
        const name = document.createElement("span");
        name.textContent = feature.properties.regione;
        const value = document.createElement("span");
        value.textContent = numberFormat.format(feature.properties[metricId]);
        button.append(name, value);
        button.addEventListener("click", () => onSelect(feature));
        item.append(button);
        regionList.append(item);
      });
    }

    function showRegion(feature, metricId, coordinates) {
      const properties = feature.properties;
      const metric = regionalMetrics[metricId];
      selectedPanel.replaceChildren();
      const heading = document.createElement("h2");
      heading.textContent = properties.regione;
      const mainValue = document.createElement("p");
      mainValue.textContent = metric.format(properties[metricId]);
      const population = document.createElement("p");
      population.textContent =
        `Totale: ${numberFormat.format(properties.popolazione)} · ` +
        `Maschi: ${numberFormat.format(properties.maschi)} · ` +
        `Femmine: ${numberFormat.format(properties.femmine)}`;
      const ages = document.createElement("p");
      ages.textContent =
        `0–14 anni: ${numberFormat.format(properties.under_15)} · ` +
        `65+: ${numberFormat.format(properties.over_64)}`;
      selectedPanel.append(heading, mainValue, population, ages);
      if (coordinates) openPopup(properties.regione, mainValue.textContent, coordinates);
    }

    function showHex(feature, metricId, coordinates) {
      const properties = feature.properties;
      const metric = currentHexMetric(metricId);
      selectedPanel.replaceChildren();
      const heading = document.createElement("h2");
      heading.textContent = `Esagono ${properties.cell_index} · ${properties.region_name}`;
      const mainValue = document.createElement("p");
      mainValue.textContent =
        `${metric.name}: ${formatHexValue(metric, properties[metric.id])}`;
      const area = document.createElement("p");
      area.textContent =
        `Territorio italiano: ${decimalFormat.format(properties.land_area_km2)} km²`;
      const cover = document.createElement("p");
      cover.textContent = `Suolo: ${properties.cover_name}`;
      const elevation = document.createElement("p");
      elevation.textContent = properties.elevation_m === null
        ? "Quota: dato non disponibile"
        : `Quota DSM: ${numberFormat.format(properties.elevation_m)} m`;
      const water = document.createElement("p");
      water.textContent = `Contesto: ${properties.water_name}`;
      selectedPanel.append(heading, mainValue, area, cover, elevation, water);
      if (coordinates) openPopup(heading.textContent, mainValue.textContent, coordinates);
    }

    function showNoSelection(isHexView) {
      selectedPanel.replaceChildren();
      const heading = document.createElement("h2");
      const message = document.createElement("p");
      if (isHexView) {
        heading.textContent = "Seleziona un esagono";
        message.textContent =
          "Esplora la copertura del suolo, la quota e gli indicatori demografici.";
      } else {
        heading.textContent = "Seleziona una regione";
        message.textContent = "La mappa mostra dati aggregati a livello regionale.";
      }
      selectedPanel.append(heading, message);
    }

    return {
      renderLegend,
      renderRegions,
      showHex,
      showNoSelection,
      showRegion,
    };
  }
