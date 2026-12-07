const WATER_COLORS = { 0: "#8eaa78", 1: "#4c91c5" };
const COVER_COLORS = {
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
const NO_DATA_COLOR = "#aeb7bd";

function now() {
  return globalThis.performance?.now?.() ?? Date.now();
}

export function projectMercator(coordinates) {
  const [longitude, latitude] = coordinates;
  const clampedLatitude = Math.max(-85.05112878, Math.min(85.05112878, latitude));
  const radians = (clampedLatitude * Math.PI) / 180;
  return [
    (longitude + 180) / 360,
    (1 - Math.asinh(Math.tan(radians)) / Math.PI) / 2,
  ];
}

export function pointInPolygon(point, ring) {
  let inside = false;
  for (let current = 0, previous = ring.length - 1; current < ring.length; previous = current++) {
    const [x, y] = ring[current];
    const [previousX, previousY] = ring[previous];
    const crosses = (y > point[1]) !== (previousY > point[1])
      && point[0] < ((previousX - x) * (point[1] - y)) / (previousY - y) + x;
    if (crosses) inside = !inside;
  }
  return inside;
}

function pathsForGeometry(geometry) {
  if (!geometry) return [];
  if (geometry.type === "Polygon") return [geometry.coordinates];
  if (geometry.type === "MultiPolygon") return geometry.coordinates;
  if (geometry.type === "LineString") return [[geometry.coordinates]];
  if (geometry.type === "MultiLineString") {
    return geometry.coordinates.map((line) => [line]);
  }
  return [];
}

export function prepareFeatures(features) {
  return features.map((feature) => {
    const polygons = pathsForGeometry(feature.geometry).map((polygon) => polygon.map(
      (ring) => ring.map(projectMercator),
    ));
    const outline = polygons[0]?.[0] ?? [];
    const center = outline.length === 0
      ? null
      : outline.slice(0, -1).reduce(
        (sum, point) => [sum[0] + point[0], sum[1] + point[1]],
        [0, 0],
      ).map((value) => value / (outline.length - 1));
    return { feature, polygons, center };
  });
}

function colorComponents(color) {
  const value = Number.parseInt(color.slice(1), 16);
  return [(value >> 16) & 255, (value >> 8) & 255, value & 255];
}

function interpolateColor(start, end, amount) {
  const first = colorComponents(start);
  const second = colorComponents(end);
  const components = first.map((value, index) =>
    Math.round(value + (second[index] - value) * amount),
  );
  return `rgb(${components.join(",")})`;
}

export function colorForValue(metric, value) {
  if (metric.kind === "cover") return COVER_COLORS[value] ?? NO_DATA_COLOR;
  if (metric.kind === "water") return WATER_COLORS[value] ?? NO_DATA_COLOR;
  if (!Number.isFinite(value)) return NO_DATA_COLOR;
  const [minimum, maximum] = metric.domain;
  if (!Number.isFinite(minimum) || !Number.isFinite(maximum) || maximum <= minimum) {
    return metric.ramp[Math.floor(metric.ramp.length / 2)] ?? NO_DATA_COLOR;
  }
  const scaled = Math.max(0, Math.min(1, (value - minimum) / (maximum - minimum)));
  const position = scaled * (metric.ramp.length - 1);
  const lowerIndex = Math.floor(position);
  const upperIndex = Math.min(metric.ramp.length - 1, lowerIndex + 1);
  return interpolateColor(metric.ramp[lowerIndex], metric.ramp[upperIndex], position - lowerIndex);
}

export class CanvasRenderer {
  constructor(context, camera) {
    this.context = context;
    this.camera = camera;
    this.frameStats = {
      frameCount: 0,
      totalFrameMs: 0,
      totalHexMs: 0,
      totalHydroMs: 0,
      totalTransportMs: 0,
      lastFrameMs: 0,
      lastLayerMs: { hexes: 0, hydro: 0, transport: 0 },
      lastVisibleFeatures: { hexes: 0, hydro: 0, transport: 0 },
    };
  }

  getPerformanceStats() {
    const { frameStats } = this;
    const frameCount = frameStats.frameCount;
    const averageFrameMs = frameCount ? frameStats.totalFrameMs / frameCount : 0;
    return {
      frameCount,
      lastFrameMs: frameStats.lastFrameMs,
      averageFrameMs,
      theoreticalDrawsPerSecond: averageFrameMs > 0 ? 1000 / averageFrameMs : null,
      lastLayerMs: { ...frameStats.lastLayerMs },
      averageLayerMs: {
        hexes: frameCount ? frameStats.totalHexMs / frameCount : 0,
        hydro: frameCount ? frameStats.totalHydroMs / frameCount : 0,
        transport: frameCount ? frameStats.totalTransportMs / frameCount : 0,
      },
      lastVisibleFeatures: { ...frameStats.lastVisibleFeatures },
    };
  }

  benchmarkRenderer(iterations, renderState) {
    if (!Number.isInteger(iterations) || iterations < 1 || iterations > 120) {
      throw new RangeError("Le iterazioni del benchmark devono essere fra 1 e 120.");
    }
    if (!renderState.metric) throw new Error("Il renderer non è ancora inizializzato.");
    const samples = [];
    const layers = { hexes: 0, hydro: 0, transport: 0 };
    for (let index = 0; index < iterations; index += 1) {
      this.draw(renderState);
      const { lastFrameMs, lastLayerMs } = this.frameStats;
      samples.push(lastFrameMs);
      layers.hexes += lastLayerMs.hexes;
      layers.hydro += lastLayerMs.hydro;
      layers.transport += lastLayerMs.transport;
    }
    samples.sort((left, right) => left - right);
    const averageFrameMs = samples.reduce((sum, value) => sum + value, 0) / iterations;
    const percentile = (fraction) => samples[
      Math.min(samples.length - 1, Math.ceil(samples.length * fraction) - 1)
    ];
    return {
      iterations,
      averageFrameMs,
      medianFrameMs: percentile(0.5),
      p95FrameMs: percentile(0.95),
      theoreticalDrawsPerSecond: averageFrameMs > 0 ? 1000 / averageFrameMs : null,
      averageLayerMs: Object.fromEntries(
        Object.entries(layers).map(([layer, total]) => [layer, total / iterations]),
      ),
      visibleFeatures: { ...this.frameStats.lastVisibleFeatures },
    };
  }

  draw({
    width,
    height,
    hexes,
    hydro,
    transport,
    metric,
    selectedIndex,
    hydroVisible,
    transportVisible,
  }) {
    if (!width || !height || !metric) return;
    const frameStarted = now();
    const context = this.context;
    context.clearRect(0, 0, width, height);
    context.fillStyle = "#e8f0ed";
    context.fillRect(0, 0, width, height);
    const selected = [];
    const lineWidth = Math.max(0.35, Math.min(1.6, this.camera.scale / 900));
    let visibleHexes = 0;
    const hexesStarted = now();
    for (const item of hexes) {
      const index = item.feature.properties.cell_index;
      if (index === selectedIndex) {
        selected.push(item);
        continue;
      }
      visibleHexes += Number(this.drawPolygon(
        item,
        colorForValue(metric, item.feature.properties[metric.id]),
        lineWidth,
        width,
        height,
      ));
    }
    for (const item of selected) {
      visibleHexes += Number(this.drawPolygon(
        item,
        colorForValue(metric, item.feature.properties[metric.id]),
        lineWidth,
        width,
        height,
        true,
      ));
    }
    const hexesMs = now() - hexesStarted;
    const hydroStarted = now();
    const visibleHydro = hydroVisible
      ? this.drawOverlay(hydro, "hydro", width, height)
      : 0;
    const hydroMs = now() - hydroStarted;
    const transportStarted = now();
    const visibleTransport = transportVisible
      ? this.drawOverlay(transport, "transport", width, height)
      : 0;
    const transportMs = now() - transportStarted;
    const frameMs = now() - frameStarted;
    const stats = this.frameStats;
    stats.frameCount += 1;
    stats.totalFrameMs += frameMs;
    stats.totalHexMs += hexesMs;
    stats.totalHydroMs += hydroMs;
    stats.totalTransportMs += transportMs;
    stats.lastFrameMs = frameMs;
    stats.lastLayerMs = { hexes: hexesMs, hydro: hydroMs, transport: transportMs };
    stats.lastVisibleFeatures = {
      hexes: visibleHexes,
      hydro: visibleHydro,
      transport: visibleTransport,
    };
  }

  isVisible(points, width, height) {
    if (points.length === 0) return false;
    let minX = Infinity;
    let maxX = -Infinity;
    let minY = Infinity;
    let maxY = -Infinity;
    for (const point of points) {
      const [x, y] = this.camera.toScreen(point);
      minX = Math.min(minX, x);
      maxX = Math.max(maxX, x);
      minY = Math.min(minY, y);
      maxY = Math.max(maxY, y);
    }
    return maxX >= 0 && minX <= width && maxY >= 0 && minY <= height;
  }

  drawPolygon(item, color, lineWidth, width, height, selected = false) {
    const context = this.context;
    let drawn = false;
    for (const polygon of item.polygons) {
      if (!this.isVisible(polygon[0], width, height)) continue;
      context.beginPath();
      for (const ring of polygon) {
        ring.forEach((point, index) => {
          const [x, y] = this.camera.toScreen(point);
          if (index === 0) context.moveTo(x, y);
          else context.lineTo(x, y);
        });
        context.closePath();
      }
      context.fillStyle = color;
      context.fill("evenodd");
      context.strokeStyle = selected ? "#14232b" : "#ffffff";
      context.lineWidth = selected ? Math.max(1.5, lineWidth * 2.5) : lineWidth;
      context.stroke();
      drawn = true;
    }
    return drawn;
  }

  drawOverlay(items, layer, width, height) {
    const context = this.context;
    let drawnFeatures = 0;
    for (const item of items) {
      const kind = item.feature.properties?.kind;
      let drawn = false;
      if (layer === "transport") {
        context.strokeStyle = kind === "road" ? "#bd653a" : "#4b4555";
        context.lineWidth = Math.max(0.7, Math.min(2, this.camera.scale / 700));
        context.setLineDash(kind === "rail" ? [4, 3] : []);
      } else if (kind === "lake") {
        context.fillStyle = "#55a8dc";
        context.strokeStyle = "#287da9";
        context.lineWidth = 0.7;
      } else {
        context.strokeStyle = "#176f9f";
        context.lineWidth = Math.max(0.7, Math.min(2, this.camera.scale / 700));
      }
      for (const polygon of item.polygons) {
        if (!this.isVisible(polygon[0], width, height)) continue;
        context.beginPath();
        for (const ring of polygon) {
          ring.forEach((point, index) => {
            const [x, y] = this.camera.toScreen(point);
            if (index === 0) context.moveTo(x, y);
            else context.lineTo(x, y);
          });
          if (layer === "hydro" && kind === "lake") context.closePath();
        }
        if (layer === "hydro" && kind === "lake") {
          context.globalAlpha = 0.62;
          context.fill();
          context.globalAlpha = 1;
        }
        context.stroke();
        drawn = true;
      }
      if (drawn) drawnFeatures += 1;
    }
    context.setLineDash([]);
    return drawnFeatures;
  }
}
