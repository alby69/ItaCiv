import assert from "node:assert/strict";
import test from "node:test";

import {
  colorForValue,
  HexCanvasMap,
  pointInPolygon,
  projectMercator,
} from "../web/hex-canvas.js";

test("Mercator projection maps the equator and central meridian to the world center", () => {
  assert.deepEqual(projectMercator([0, 0]), [0.5, 0.5]);
});

test("point-in-polygon distinguishes points inside and outside a ring", () => {
  const ring = [[0, 0], [1, 0], [1, 1], [0, 1], [0, 0]];
  assert.equal(pointInPolygon([0.5, 0.5], ring), true);
  assert.equal(pointInPolygon([1.5, 0.5], ring), false);
});

test("continuous and categorical lens values receive stable Canvas colors", () => {
  assert.equal(colorForValue({ kind: "cover" }, 80), "#3488c5");
  assert.equal(colorForValue({ kind: "water" }, 1), "#4c91c5");
  assert.equal(
    colorForValue({ kind: "continuous", domain: [0, 10], ramp: ["#000000", "#ffffff"] }, 5),
    "rgb(128,128,128)",
  );
  assert.equal(
    colorForValue({ kind: "continuous", domain: [0, 10], ramp: ["#000000", "#ffffff"] }, null),
    "#aeb7bd",
  );
});

test("Canvas hex selection uses the same projected geometry as rendering", () => {
  const originalWindow = globalThis.window;
  const originalResizeObserver = globalThis.ResizeObserver;
  globalThis.window = { devicePixelRatio: 1 };
  globalThis.ResizeObserver = class {
    observe() {}
    disconnect() {}
  };
  const listeners = new Map();
  let canvasBounds = { left: 20, top: 30, width: 800, height: 600 };
  const context = {
    setTransform() {},
    clearRect() {},
    fillRect() {},
    beginPath() {},
    moveTo() {},
    lineTo() {},
    closePath() {},
    fill() {},
    stroke() {},
    setLineDash() {},
  };
  const canvas = {
    width: 0,
    height: 0,
    style: {},
    getContext: () => context,
    getBoundingClientRect: () => canvasBounds,
    addEventListener: (name, callback) => listeners.set(name, callback),
    setPointerCapture() {},
  };
  const feature = {
    type: "Feature",
    properties: { cell_index: 7, cover: 80 },
    geometry: {
      type: "Polygon",
      coordinates: [[[11, 41], [13, 41], [13, 43], [11, 43], [11, 41]]],
    },
  };
  const adjacentFeature = {
    ...feature,
    properties: { cell_index: 8, cover: 40 },
    geometry: {
      type: "Polygon",
      coordinates: [[[13.1, 41], [15.1, 41], [15.1, 43], [13.1, 43], [13.1, 41]]],
    },
  };
  let selected = null;
  try {
    const map = new HexCanvasMap(canvas, { onSelect: (value) => { selected = value; }, onHover() {} });
    map.setData({
      hexes: { features: [feature, adjacentFeature] },
      hydro: { features: [] },
      transport: { features: [] },
    });
    map.setOptions({
      metric: { id: "cover", kind: "cover" },
      selectedIndex: null,
      hydroVisible: false,
      transportVisible: false,
    });
    const [centerX, centerY] = projectMercator([12, 42]);
    const camera = { centerX, centerY, zoom: 1.75 };
    map.setCamera(camera);
    const restoredCamera = map.getCamera();
    assert.ok(Math.abs(restoredCamera.centerX - camera.centerX) < 1e-12);
    assert.ok(Math.abs(restoredCamera.centerY - camera.centerY) < 1e-12);
    assert.ok(Math.abs(restoredCamera.zoom - camera.zoom) < 1e-12);
    canvasBounds = { ...canvasBounds, width: 390, height: 460 };
    map.resize();
    const resizedCamera = map.getCamera();
    assert.ok(Math.abs(resizedCamera.centerX - camera.centerX) < 1e-12);
    assert.ok(Math.abs(resizedCamera.centerY - camera.centerY) < 1e-12);
    assert.ok(Math.abs(resizedCamera.zoom - camera.zoom) < 1e-12);
    const [x, y] = map.screenPoint(projectMercator([12, 42]));
    const pointer = { button: 0, pointerId: 1, clientX: 20 + x, clientY: 30 + y };
    listeners.get("pointerdown")(pointer);
    listeners.get("pointerup")(pointer);
    assert.equal(selected, feature);
    map.setOptions({
      metric: { id: "cover", kind: "cover" },
      selectedIndex: 7,
      hydroVisible: false,
      transportVisible: false,
    });
    let keyboardEventPrevented = false;
    listeners.get("keydown")({
      key: "ArrowRight",
      shiftKey: false,
      preventDefault() { keyboardEventPrevented = true; },
    });
    assert.equal(selected, adjacentFeature);
    assert.equal(keyboardEventPrevented, true);
    const cameraBeforePan = map.getCamera();
    listeners.get("keydown")({
      key: "ArrowLeft",
      shiftKey: true,
      preventDefault() {},
    });
    assert.ok(map.getCamera().centerX < cameraBeforePan.centerX);
    const zoomBeforeKey = map.getCamera().zoom;
    listeners.get("keydown")({
      key: "+",
      shiftKey: true,
      preventDefault() {},
    });
    assert.ok(map.getCamera().zoom > zoomBeforeKey);
    const zoomBeforePinch = map.getCamera().zoom;
    listeners.get("pointerdown")({
      button: 0,
      pointerId: 2,
      clientX: 120,
      clientY: 130,
    });
    listeners.get("pointerdown")({
      button: 0,
      pointerId: 3,
      clientX: 220,
      clientY: 130,
    });
    listeners.get("pointermove")({
      pointerId: 3,
      clientX: 320,
      clientY: 130,
    });
    assert.ok(map.getCamera().zoom > zoomBeforePinch);
    listeners.get("pointerup")({ pointerId: 2 });
    listeners.get("pointerup")({ pointerId: 3 });
    assert.equal(map.focusCoordinates([12, 42]), feature);
    assert.equal(selected, feature);
    assert.equal(map.focusCoordinates([0, 0]), null);
    const stats = map.getPerformanceStats();
    assert.ok(stats.frameCount > 0);
    assert.ok(stats.averageFrameMs >= 0);
    assert.ok(stats.averageLayerMs.hexes >= 0);
    const benchmark = map.benchmarkRenderer(3);
    assert.equal(benchmark.iterations, 3);
    assert.ok(benchmark.averageFrameMs >= 0);
    assert.ok(benchmark.p95FrameMs >= 0);
    assert.throws(() => map.benchmarkRenderer(0), RangeError);
    map.destroy();
  } finally {
    if (originalWindow === undefined) delete globalThis.window;
    else globalThis.window = originalWindow;
    if (originalResizeObserver === undefined) delete globalThis.ResizeObserver;
    else globalThis.ResizeObserver = originalResizeObserver;
  }
});
