import { CanvasCamera } from "./camera.js";
import {
  CanvasRenderer,
  colorForValue as renderColorForValue,
} from "./render.js";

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
const INITIAL_BOUNDS = [[6.2, 35.3], [19.1, 47.4]];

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

function prepareFeatures(features) {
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
  return renderColorForValue(metric, value);
}

export class HexCanvasMap {
  constructor(canvas, { onSelect, onHover, onCameraChange = () => {} }) {
    this.canvas = canvas;
    this.context = canvas.getContext("2d");
    if (!this.context) throw new Error("Canvas 2D non è disponibile in questo browser.");
    this.onSelect = onSelect;
    this.onHover = onHover;
    this.onCameraChange = onCameraChange;
    this.camera = new CanvasCamera([
      projectMercator([INITIAL_BOUNDS[0][0], INITIAL_BOUNDS[1][1]]),
      projectMercator([INITIAL_BOUNDS[1][0], INITIAL_BOUNDS[0][1]]),
    ]);
    this.renderer = new CanvasRenderer(this.context, this.camera);
    this.hexes = [];
    this.hydro = [];
    this.transport = [];
    this.metric = null;
    this.selectedIndex = null;
    this.keyboardIndex = null;
    this.hydroVisible = true;
    this.transportVisible = false;
    this.drag = null;
    this.pointers = new Map();
    this.pinch = null;
    this.resizeObserver = new ResizeObserver(() => this.resize());
    this.resizeObserver.observe(canvas);
    this.bindEvents();
    this.resize();
  }

  setData({ hexes, hydro, transport }) {
    this.hexes = prepareFeatures(hexes.features);
    this.hydro = prepareFeatures(hydro.features);
    this.transport = prepareFeatures(transport.features);
    this.fit();
  }

  setOptions({ metric, selectedIndex, hydroVisible, transportVisible }) {
    this.metric = metric;
    this.selectedIndex = selectedIndex;
    this.keyboardIndex = selectedIndex;
    this.hydroVisible = hydroVisible;
    this.transportVisible = transportVisible;
    this.draw();
  }

  getCamera() {
    return this.camera.getViewState();
  }

  setCamera(state) {
    if (!this.camera.setViewState(state)) return;
    this.draw();
  }

  getPerformanceStats() {
    return this.renderer.getPerformanceStats();
  }

  benchmarkRenderer(iterations = 30) {
    return this.renderer.benchmarkRenderer(iterations, this.renderState());
  }

  destroy() {
    this.resizeObserver.disconnect();
  }

  bindEvents() {
    this.canvas.addEventListener("pointerdown", (event) => {
      if (event.button !== 0) return;
      const bounds = this.canvas.getBoundingClientRect();
      this.pointers.set(event.pointerId, {
        x: event.clientX - bounds.left,
        y: event.clientY - bounds.top,
      });
      this.canvas.setPointerCapture(event.pointerId);
      if (this.pointers.size === 2) {
        this.drag = null;
        this.startPinch();
        return;
      }
      this.drag = {
        pointerId: event.pointerId,
        x: event.clientX,
        y: event.clientY,
        startX: event.clientX,
        startY: event.clientY,
        moved: false,
      };
    });
    this.canvas.addEventListener("pointermove", (event) => {
      const pointer = this.pointers.get(event.pointerId);
      if (pointer && this.pinch) {
        const bounds = this.canvas.getBoundingClientRect();
        pointer.x = event.clientX - bounds.left;
        pointer.y = event.clientY - bounds.top;
        this.updatePinch();
        return;
      }
      if (this.drag?.pointerId === event.pointerId) {
        if (pointer) {
          const bounds = this.canvas.getBoundingClientRect();
          pointer.x = event.clientX - bounds.left;
          pointer.y = event.clientY - bounds.top;
        }
        const deltaX = event.clientX - this.drag.x;
        const deltaY = event.clientY - this.drag.y;
        this.drag.x = event.clientX;
        this.drag.y = event.clientY;
        this.drag.moved ||= Math.hypot(
          event.clientX - this.drag.startX,
          event.clientY - this.drag.startY,
        ) > 4;
        this.camera.pan(deltaX, deltaY);
        this.draw();
        this.onCameraChange(this.getCamera());
        return;
      }
      const feature = this.hitTest(event);
      this.canvas.style.cursor = feature ? "pointer" : "grab";
      this.onHover(feature, event.offsetX, event.offsetY);
    });
    this.canvas.addEventListener("pointerup", (event) => {
      this.pointers.delete(event.pointerId);
      if (this.pinch) {
        this.pinch = null;
        this.drag = null;
        return;
      }
      if (this.drag?.pointerId !== event.pointerId) return;
      if (!this.drag.moved) {
        const feature = this.hitTest(event);
        if (feature) this.onSelect(feature);
      }
      this.drag = null;
      this.canvas.style.cursor = "grab";
    });
    this.canvas.addEventListener("pointercancel", (event) => {
      this.pointers.delete(event.pointerId);
      this.pinch = null;
      this.drag = null;
    });
    this.canvas.addEventListener("wheel", (event) => {
      event.preventDefault();
      const bounds = this.canvas.getBoundingClientRect();
      this.zoomAt(
        event.offsetX ?? event.clientX - bounds.left,
        event.offsetY ?? event.clientY - bounds.top,
        event.deltaY < 0 ? 1.15 : 1 / 1.15,
      );
    }, { passive: false });
    this.canvas.addEventListener("dblclick", (event) => {
      this.zoomAt(event.offsetX, event.offsetY, 1.5);
    });
    this.canvas.addEventListener("keydown", (event) => {
      if (event.key === "+" || event.key === "=") this.zoomAt(this.width / 2, this.height / 2, 1.2);
      else if (event.key === "-") this.zoomAt(this.width / 2, this.height / 2, 1 / 1.2);
      else if (event.shiftKey && event.key === "ArrowLeft") this.camera.pan(40, 0);
      else if (event.shiftKey && event.key === "ArrowRight") this.camera.pan(-40, 0);
      else if (event.shiftKey && event.key === "ArrowUp") this.camera.pan(0, 40);
      else if (event.shiftKey && event.key === "ArrowDown") this.camera.pan(0, -40);
      else if (event.key === "ArrowLeft") this.moveSelection(-1, 0);
      else if (event.key === "ArrowRight") this.moveSelection(1, 0);
      else if (event.key === "ArrowUp") this.moveSelection(0, -1);
      else if (event.key === "ArrowDown") this.moveSelection(0, 1);
      else return;
      event.preventDefault();
      this.draw();
      this.onCameraChange(this.getCamera());
    });
  }

  moveSelection(directionX, directionY) {
    if (this.hexes.length === 0) return;
    const current = this.hexes.find(
      (item) => item.feature.properties.cell_index === this.keyboardIndex,
    );
    if (!current) {
      const centerX = this.width / 2;
      const centerY = this.height / 2;
      const first = this.hexes.reduce((closest, item) => {
        if (!item.center) return closest;
        const [x, y] = this.screenPoint(item.center);
        const distance = Math.hypot(x - centerX, y - centerY);
        return !closest || distance < closest.distance
          ? { item, distance }
          : closest;
      }, null);
      if (first) this.selectByKeyboard(first.item);
      return;
    }

    const [currentX, currentY] = this.screenPoint(current.center);
    let best = null;
    for (const item of this.hexes) {
      if (item === current || !item.center) continue;
      const [x, y] = this.screenPoint(item.center);
      const deltaX = x - currentX;
      const deltaY = y - currentY;
      const forward = deltaX * directionX + deltaY * directionY;
      if (forward <= 0) continue;
      const lateral = Math.abs(deltaX * directionY - deltaY * directionX);
      const score = Math.hypot(deltaX, deltaY) + lateral;
      if (!best || score < best.score) best = { item, score };
    }
    if (best) this.selectByKeyboard(best.item);
  }

  selectByKeyboard(item) {
    this.keyboardIndex = item.feature.properties.cell_index;
    this.onSelect(item.feature);
  }

  resize() {
    const bounds = this.canvas.getBoundingClientRect();
    if (bounds.width === 0 || bounds.height === 0) return;
    const dpr = window.devicePixelRatio || 1;
    const width = Math.round(bounds.width * dpr);
    const height = Math.round(bounds.height * dpr);
    if (this.canvas.width !== width || this.canvas.height !== height) {
      this.canvas.width = width;
      this.canvas.height = height;
      this.context.setTransform(dpr, 0, 0, dpr, 0, 0);
    }
    this.width = bounds.width;
    this.height = bounds.height;
    this.camera.resize(this.width, this.height);
    this.draw();
  }

  fit() {
    if (!this.width || !this.height) return;
    this.camera.fit();
    this.draw();
  }

  zoomAt(x, y, factor) {
    this.camera.zoomAt(x, y, factor);
    this.draw();
    this.onCameraChange(this.getCamera());
  }

  startPinch() {
    const [first, second] = [...this.pointers.values()];
    const centerX = (first.x + second.x) / 2;
    const centerY = (first.y + second.y) / 2;
    const [worldX, worldY] = this.camera.toWorld([centerX, centerY]);
    this.pinch = {
      distance: Math.max(1, Math.hypot(second.x - first.x, second.y - first.y)),
      zoom: this.getCamera().zoom,
      worldX,
      worldY,
    };
  }

  updatePinch() {
    if (!this.pinch || this.pointers.size < 2) return;
    const [first, second] = [...this.pointers.values()];
    const centerX = (first.x + second.x) / 2;
    const centerY = (first.y + second.y) / 2;
    const distance = Math.hypot(second.x - first.x, second.y - first.y);
    this.camera.zoomAround({
      screenX: centerX,
      screenY: centerY,
      worldX: this.pinch.worldX,
      worldY: this.pinch.worldY,
      zoom: this.pinch.zoom * (distance / this.pinch.distance),
    });
    this.draw();
    this.onCameraChange(this.getCamera());
  }

  screenPoint(point) {
    return this.camera.toScreen(point);
  }

  focusCoordinates(coordinates, zoom = 4.5) {
    const point = projectMercator(coordinates);
    const item = this.hexes.find(({ polygons }) =>
      polygons.some((polygon) => pointInPolygon(point, polygon[0])),
    );
    if (!item) return null;
    this.camera.setViewState({
      centerX: point[0],
      centerY: point[1],
      zoom: Math.max(this.getCamera()?.zoom ?? 1, zoom),
    });
    this.draw();
    this.onCameraChange(this.getCamera());
    this.onSelect(item.feature);
    return item.feature;
  }

  renderState() {
    return {
      width: this.width,
      height: this.height,
      hexes: this.hexes,
      hydro: this.hydro,
      transport: this.transport,
      metric: this.metric,
      selectedIndex: this.selectedIndex,
      hydroVisible: this.hydroVisible,
      transportVisible: this.transportVisible,
    };
  }

  draw() {
    this.renderer.draw(this.renderState());
  }

  hitTest(event) {
    const bounds = this.canvas.getBoundingClientRect();
    const x = (event.clientX ?? bounds.left + event.offsetX) - bounds.left;
    const y = (event.clientY ?? bounds.top + event.offsetY) - bounds.top;
    const point = this.camera.toWorld([x, y]);
    for (let index = this.hexes.length - 1; index >= 0; index -= 1) {
      const item = this.hexes[index];
      const ring = item.polygons[0]?.[0];
      if (ring && pointInPolygon(point, ring)) return item.feature;
    }
    return null;
  }
}
