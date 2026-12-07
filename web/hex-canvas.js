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
const INITIAL_BOUNDS = [[6.2, 35.3], [19.1, 47.4]];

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

export class HexCanvasMap {
  constructor(canvas, { onSelect, onHover, onCameraChange = () => {} }) {
    this.canvas = canvas;
    this.context = canvas.getContext("2d");
    if (!this.context) throw new Error("Canvas 2D non è disponibile in questo browser.");
    this.onSelect = onSelect;
    this.onHover = onHover;
    this.onCameraChange = onCameraChange;
    this.hexes = [];
    this.hydro = [];
    this.transport = [];
    this.metric = null;
    this.selectedIndex = null;
    this.keyboardIndex = null;
    this.hydroVisible = true;
    this.transportVisible = false;
    this.scale = 1;
    this.offsetX = 0;
    this.offsetY = 0;
    this.drag = null;
    this.pointers = new Map();
    this.pinch = null;
    this.lastSize = [0, 0];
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
    if (!this.width || !this.height || !this.fitScale) return null;
    return {
      centerX: (this.width / 2 - this.offsetX) / this.scale,
      centerY: (this.height / 2 - this.offsetY) / this.scale,
      zoom: this.scale / this.fitScale,
    };
  }

  setCamera({ centerX, centerY, zoom }) {
    if (
      !this.width
      || !this.height
      || !this.fitScale
      || !Number.isFinite(centerX)
      || !Number.isFinite(centerY)
      || !Number.isFinite(zoom)
    ) return;
    this.scale = Math.max(30, Math.min(30000, this.fitScale * zoom));
    this.offsetX = this.width / 2 - centerX * this.scale;
    this.offsetY = this.height / 2 - centerY * this.scale;
    this.draw();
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
        this.offsetX += deltaX;
        this.offsetY += deltaY;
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
      else if (event.shiftKey && event.key === "ArrowLeft") this.offsetX += 40;
      else if (event.shiftKey && event.key === "ArrowRight") this.offsetX -= 40;
      else if (event.shiftKey && event.key === "ArrowUp") this.offsetY += 40;
      else if (event.shiftKey && event.key === "ArrowDown") this.offsetY -= 40;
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
    const sizeChanged = this.lastSize[0] !== bounds.width || this.lastSize[1] !== bounds.height;
    const previousCamera = sizeChanged ? this.getCamera() : null;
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
    if (sizeChanged) {
      this.lastSize = [this.width, this.height];
      if (previousCamera) {
        this.fitScale = this.calculateFitScale();
        this.setCamera(previousCamera);
      } else {
        this.fit();
      }
    } else {
      this.draw();
    }
  }

  fit() {
    if (!this.width || !this.height) return;
    this.fitScale = this.calculateFitScale();
    this.scale = this.fitScale;
    const [[west, south], [east, north]] = INITIAL_BOUNDS;
    const topLeft = projectMercator([west, north]);
    const bottomRight = projectMercator([east, south]);
    this.offsetX = (this.width - this.scale * (topLeft[0] + bottomRight[0])) / 2;
    this.offsetY = (this.height - this.scale * (topLeft[1] + bottomRight[1])) / 2;
    this.draw();
  }

  calculateFitScale() {
    const [[west, south], [east, north]] = INITIAL_BOUNDS;
    const topLeft = projectMercator([west, north]);
    const bottomRight = projectMercator([east, south]);
    const boundsWidth = bottomRight[0] - topLeft[0];
    const boundsHeight = bottomRight[1] - topLeft[1];
    return Math.max(1, Math.min((this.width - 40) / boundsWidth, (this.height - 40) / boundsHeight));
  }

  zoomAt(x, y, factor) {
    const nextScale = Math.max(30, Math.min(30000, this.scale * factor));
    const ratio = nextScale / this.scale;
    this.offsetX = x - (x - this.offsetX) * ratio;
    this.offsetY = y - (y - this.offsetY) * ratio;
    this.scale = nextScale;
    this.draw();
    this.onCameraChange(this.getCamera());
  }

  startPinch() {
    const [first, second] = [...this.pointers.values()];
    const centerX = (first.x + second.x) / 2;
    const centerY = (first.y + second.y) / 2;
    this.pinch = {
      distance: Math.max(1, Math.hypot(second.x - first.x, second.y - first.y)),
      scale: this.scale,
      worldX: (centerX - this.offsetX) / this.scale,
      worldY: (centerY - this.offsetY) / this.scale,
    };
  }

  updatePinch() {
    if (!this.pinch || this.pointers.size < 2) return;
    const [first, second] = [...this.pointers.values()];
    const centerX = (first.x + second.x) / 2;
    const centerY = (first.y + second.y) / 2;
    const distance = Math.hypot(second.x - first.x, second.y - first.y);
    this.scale = Math.max(
      30,
      Math.min(30000, this.pinch.scale * (distance / this.pinch.distance)),
    );
    this.offsetX = centerX - this.pinch.worldX * this.scale;
    this.offsetY = centerY - this.pinch.worldY * this.scale;
    this.draw();
    this.onCameraChange(this.getCamera());
  }

  screenPoint(point) {
    return [this.offsetX + point[0] * this.scale, this.offsetY + point[1] * this.scale];
  }

  draw() {
    if (!this.width || !this.height || !this.metric) return;
    const context = this.context;
    context.clearRect(0, 0, this.width, this.height);
    context.fillStyle = "#e8f0ed";
    context.fillRect(0, 0, this.width, this.height);
    const selected = [];
    const lineWidth = Math.max(0.35, Math.min(1.6, this.scale / 900));
    for (const item of this.hexes) {
      const index = item.feature.properties.cell_index;
      if (index === this.selectedIndex) {
        selected.push(item);
        continue;
      }
      this.drawPolygon(item, colorForValue(this.metric, item.feature.properties[this.metric.id]), lineWidth);
    }
    for (const item of selected) {
      this.drawPolygon(item, colorForValue(this.metric, item.feature.properties[this.metric.id]), lineWidth, true);
    }
    if (this.hydroVisible) this.drawOverlay(this.hydro, "hydro");
    if (this.transportVisible) this.drawOverlay(this.transport, "transport");
  }

  isVisible(points) {
    if (points.length === 0) return false;
    let minX = Infinity;
    let maxX = -Infinity;
    let minY = Infinity;
    let maxY = -Infinity;
    for (const point of points) {
      const [x, y] = this.screenPoint(point);
      minX = Math.min(minX, x);
      maxX = Math.max(maxX, x);
      minY = Math.min(minY, y);
      maxY = Math.max(maxY, y);
    }
    return maxX >= 0 && minX <= this.width && maxY >= 0 && minY <= this.height;
  }

  drawPolygon(item, color, lineWidth, selected = false) {
    const context = this.context;
    for (const polygon of item.polygons) {
      if (!this.isVisible(polygon[0])) continue;
      context.beginPath();
      for (const ring of polygon) {
        ring.forEach((point, index) => {
          const [x, y] = this.screenPoint(point);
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
    }
  }

  drawOverlay(items, layer) {
    const context = this.context;
    for (const item of items) {
      const kind = item.feature.properties?.kind;
      if (layer === "transport") {
        context.strokeStyle = kind === "road" ? "#bd653a" : "#4b4555";
        context.lineWidth = Math.max(0.7, Math.min(2, this.scale / 700));
        context.setLineDash(kind === "rail" ? [4, 3] : []);
      } else if (kind === "lake") {
        context.fillStyle = "#55a8dc";
        context.strokeStyle = "#287da9";
        context.lineWidth = 0.7;
      } else {
        context.strokeStyle = "#176f9f";
        context.lineWidth = Math.max(0.7, Math.min(2, this.scale / 700));
      }
      for (const polygon of item.polygons) {
        if (!this.isVisible(polygon[0])) continue;
        context.beginPath();
        for (const ring of polygon) {
          ring.forEach((point, index) => {
            const [x, y] = this.screenPoint(point);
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
      }
    }
    context.setLineDash([]);
  }

  hitTest(event) {
    const bounds = this.canvas.getBoundingClientRect();
    const x = (event.clientX ?? bounds.left + event.offsetX) - bounds.left;
    const y = (event.clientY ?? bounds.top + event.offsetY) - bounds.top;
    const point = [(x - this.offsetX) / this.scale, (y - this.offsetY) / this.scale];
    for (let index = this.hexes.length - 1; index >= 0; index -= 1) {
      const item = this.hexes[index];
      const ring = item.polygons[0]?.[0];
      if (ring && pointInPolygon(point, ring)) return item.feature;
    }
    return null;
  }
}
