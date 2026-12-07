import assert from "node:assert/strict";
import test from "node:test";

import { CanvasCamera } from "../web/camera.js";

test("camera fits, serializes and restores center and relative zoom", () => {
  const camera = new CanvasCamera([[0.45, 0.35], [0.55, 0.65]]);
  camera.resize(800, 600);
  const initial = camera.getViewState();
  assert.ok(initial);
  assert.ok(Math.abs(initial.centerX - 0.5) < 1e-12);
  assert.ok(Math.abs(initial.centerY - 0.5) < 1e-12);
  assert.equal(initial.zoom, 1);

  const view = { centerX: 0.52, centerY: 0.43, zoom: 2.25 };
  assert.equal(camera.setViewState(view), true);
  const restored = camera.getViewState();
  assert.ok(Math.abs(restored.centerX - view.centerX) < 1e-12);
  assert.ok(Math.abs(restored.centerY - view.centerY) < 1e-12);
  assert.ok(Math.abs(restored.zoom - view.zoom) < 1e-12);
});

test("zoom keeps the world point under the cursor fixed", () => {
  const camera = new CanvasCamera([[0.4, 0.3], [0.6, 0.7]]);
  camera.resize(900, 600);
  const screenPoint = [240, 370];
  const worldPoint = camera.toWorld(screenPoint);
  camera.zoomAt(screenPoint[0], screenPoint[1], 1.8);
  const zoomedWorldPoint = camera.toWorld(screenPoint);
  assert.ok(Math.abs(zoomedWorldPoint[0] - worldPoint[0]) < 1e-12);
  assert.ok(Math.abs(zoomedWorldPoint[1] - worldPoint[1]) < 1e-12);
});

test("resize preserves camera center and relative zoom", () => {
  const camera = new CanvasCamera([[0.4, 0.3], [0.6, 0.7]]);
  camera.resize(900, 600);
  camera.setViewState({ centerX: 0.51, centerY: 0.48, zoom: 1.65 });
  camera.resize(390, 720);
  const resized = camera.getViewState();
  assert.ok(Math.abs(resized.centerX - 0.51) < 1e-12);
  assert.ok(Math.abs(resized.centerY - 0.48) < 1e-12);
  assert.ok(Math.abs(resized.zoom - 1.65) < 1e-12);
});
