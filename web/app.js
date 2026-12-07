(() => {
  const colors = ["#eff6e8", "#cfe5b4", "#91c47b", "#4d9b66", "#176b4d"];
  const metrics = {
    popolazione: {
      label: "Popolazione",
      format: (value) => `${new Intl.NumberFormat("it-IT").format(value)} residenti`,
    },
    densita_ab_km2: {
      label: "Densità abitativa",
      format: (value) => `${new Intl.NumberFormat("it-IT", { maximumFractionDigits: 1 }).format(value)} ab./km²`,
    },
    percentuale_over_64: {
      label: "Residenti di 65 anni e oltre",
      format: (value) => `${new Intl.NumberFormat("it-IT", { maximumFractionDigits: 1 }).format(value)}%`,
    },
  };

  const numberFormat = new Intl.NumberFormat("it-IT");
  const status = document.getElementById("status");
  const lens = document.getElementById("lens");
  const legend = document.getElementById("legend");
  const regionList = document.getElementById("regions");
  const selectedPanel = document.getElementById("selected");
  let geojson;
  let selectedCode = null;
  let map;

  function setStatus(message, isError = false) {
    status.textContent = message;
    status.dataset.error = String(isError);
  }

  function colorExpression(metric) {
    const values = geojson.features
      .map((feature) => feature.properties[metric])
      .sort((a, b) => a - b);
    const expression = ["step", ["get", metric], colors[0]];
    const breaks = [];
    for (let index = 1; index < colors.length; index += 1) {
      const position = Math.floor((index * (values.length - 1)) / colors.length);
      const threshold = values[position];
      breaks.push(threshold);
      expression.push(threshold, colors[index]);
    }
    return { expression, breaks };
  }

  function renderLegend(metric) {
    const { breaks } = colorExpression(metric);
    legend.replaceChildren();
    colors.forEach((color, index) => {
      const row = document.createElement("div");
      row.className = "legend-row";
      const swatch = document.createElement("span");
      swatch.className = "legend-swatch";
      swatch.style.backgroundColor = color;
      const label = document.createElement("span");
      if (index === 0) {
        label.textContent = `≤ ${numberFormat.format(breaks[0] ?? 0)}`;
      } else if (index === colors.length - 1) {
        label.textContent = `> ${numberFormat.format(breaks[index - 1])}`;
      } else {
        label.textContent = `${numberFormat.format(breaks[index - 1])} – ${numberFormat.format(breaks[index])}`;
      }
      row.append(swatch, label);
      legend.append(row);
    });
  }

  function renderRegions() {
    const metric = lens.value;
    const sorted = [...geojson.features].sort(
      (a, b) => b.properties[metric] - a.properties[metric],
    );
    regionList.replaceChildren();
    sorted.forEach((feature) => {
      const item = document.createElement("li");
      const button = document.createElement("button");
      button.className = "region-button";
      button.type = "button";
      button.dataset.code = feature.properties.codice_regione;
      button.setAttribute("aria-pressed", String(button.dataset.code === selectedCode));
      const name = document.createElement("span");
      name.textContent = feature.properties.regione;
      const value = document.createElement("span");
      value.textContent = numberFormat.format(feature.properties[metric]);
      button.append(name, value);
      button.addEventListener("click", () => selectRegion(feature));
      item.append(button);
      regionList.append(item);
    });
  }

  function showRegion(feature, coordinates) {
    const properties = feature.properties;
    const metric = metrics[lens.value];
    selectedPanel.replaceChildren();
    const heading = document.createElement("h2");
    heading.textContent = properties.regione;
    const mainValue = document.createElement("p");
    mainValue.textContent = metric.format(properties[lens.value]);
    const population = document.createElement("p");
    population.textContent = `Totale: ${numberFormat.format(properties.popolazione)} · Maschi: ${numberFormat.format(properties.maschi)} · Femmine: ${numberFormat.format(properties.femmine)}`;
    const ages = document.createElement("p");
    ages.textContent = `0–14 anni: ${numberFormat.format(properties.under_15)} · 65+: ${numberFormat.format(properties.over_64)}`;
    selectedPanel.append(heading, mainValue, population, ages);

    if (coordinates) {
      const popup = document.createElement("div");
      popup.className = "popup";
      const popupTitle = document.createElement("h2");
      popupTitle.className = "popup-title";
      popupTitle.textContent = properties.regione;
      const popupDetail = document.createElement("p");
      popupDetail.className = "popup-detail";
      popupDetail.textContent = metric.format(properties[lens.value]);
      popup.append(popupTitle, popupDetail);
      new maplibregl.Popup({ closeButton: true, offset: 10 })
        .setLngLat(coordinates)
        .setDOMContent(popup)
        .addTo(map);
    }
  }

  function selectRegion(feature, coordinates) {
    const nextCode = feature.properties.codice_regione;
    if (selectedCode && selectedCode !== nextCode && map.getSource("regions")) {
      map.setFeatureState(
        { source: "regions", id: selectedCode },
        { selected: false },
      );
    }
    selectedCode = nextCode;
    map.setFeatureState({ source: "regions", id: selectedCode }, { selected: true });
    document.querySelectorAll(".region-button").forEach((button) => {
      button.setAttribute("aria-pressed", String(button.dataset.code === selectedCode));
    });
    showRegion(feature, coordinates);
  }

  function updateLens() {
    const metric = lens.value;
    const { expression } = colorExpression(metric);
    map.setPaintProperty("regions-fill", "fill-color", expression);
    renderLegend(metric);
    renderRegions();
    if (selectedCode) {
      const selectedFeature = geojson.features.find(
        (feature) => feature.properties.codice_regione === selectedCode,
      );
      if (selectedFeature) showRegion(selectedFeature);
    }
  }

  async function start() {
    if (!window.maplibregl) {
      throw new Error("MapLibre non è stato caricato. Controlla la connessione e ricarica la pagina.");
    }
    const response = await fetch("./data/it-pop-2026.geojson");
    if (!response.ok) {
      throw new Error(`Caricamento dei dati non riuscito (HTTP ${response.status}). Esegui prima la pipeline.`);
    }
    geojson = await response.json();
    if (geojson.type !== "FeatureCollection" || geojson.features.length !== 20) {
      throw new Error("Il GeoJSON non contiene le 20 regioni attese.");
    }

    map = new maplibregl.Map({
      container: "map",
      style: "https://demotiles.maplibre.org/style.json",
      center: [12.5, 42.5],
      zoom: 4.7,
      attributionControl: true,
    });
    map.addControl(new maplibregl.NavigationControl(), "top-right");
    map.on("load", () => {
      map.addSource("regions", {
        type: "geojson",
        data: geojson,
        promoteId: "codice_regione",
      });
      map.addLayer({
        id: "regions-fill",
        type: "fill",
        source: "regions",
        paint: {
          "fill-color": colorExpression(lens.value).expression,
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
        paint: { "line-color": "#ffffff", "line-width": 1.1 },
      });
      map.fitBounds([[6.2, 35.3], [19.1, 47.4]], { padding: 22, duration: 0 });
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
      renderLegend(lens.value);
      renderRegions();
      setStatus("Dati regionali ISTAT · riferimento 1 gennaio 2026");
    });
  }

  lens.addEventListener("change", updateLens);
  start().catch((error) => {
    setStatus(error.message, true);
    console.error(error);
  });
})();
