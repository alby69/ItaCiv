const STATE_KEYS = [
  "view",
  "lens",
  "cell",
  "region",
  "cx",
  "cy",
  "z",
  "hydro",
  "transport",
];

function finiteParameter(params, key) {
  const raw = params.get(key);
  if (raw === null || raw.trim() === "") return null;
  const value = Number(raw);
  return Number.isFinite(value) ? value : null;
}

export function parseMapUrlState(search) {
  const params = new URLSearchParams(search);
  const cell = finiteParameter(params, "cell");
  const centerX = finiteParameter(params, "cx");
  const centerY = finiteParameter(params, "cy");
  const zoom = finiteParameter(params, "z");
  const camera = centerX !== null && centerY !== null && zoom !== null && zoom > 0
    ? { centerX, centerY, zoom }
    : null;
  const booleanParameter = (key) => {
    const value = params.get(key);
    return value === "1" ? true : value === "0" ? false : null;
  };
  return {
    view: params.get("view") === "regions" ? "regions" : "hex",
    lens: params.get("lens"),
    cell: cell !== null && Number.isInteger(cell) && cell >= 0 ? cell : null,
    region: params.get("region") || null,
    camera,
    hydroVisible: booleanParameter("hydro"),
    transportVisible: booleanParameter("transport"),
  };
}

export function writeMapUrlState(state, browser = window) {
  const url = new URL(browser.location.href);
  STATE_KEYS.forEach((key) => url.searchParams.delete(key));
  url.searchParams.set("view", state.view);
  url.searchParams.set("lens", state.lens);
  if (state.cell !== null && state.cell !== undefined) {
    url.searchParams.set("cell", String(state.cell));
  }
  if (state.region) url.searchParams.set("region", state.region);
  if (state.camera) {
    url.searchParams.set("cx", state.camera.centerX.toFixed(7));
    url.searchParams.set("cy", state.camera.centerY.toFixed(7));
    url.searchParams.set("z", state.camera.zoom.toFixed(3));
  }
  url.searchParams.set("hydro", state.hydroVisible ? "1" : "0");
  url.searchParams.set("transport", state.transportVisible ? "1" : "0");
  browser.history.replaceState(browser.history.state, "", url);
  return url.href;
}
