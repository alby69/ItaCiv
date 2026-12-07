import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

import {
  centerKm,
  indexToRowCol,
  neighbors,
  pointToCell,
  rowColToIndex,
  verticesKm,
} from "../web/hex.mjs";

const fixture = JSON.parse(
  readFileSync(new URL("./fixtures/hex_cases.json", import.meta.url), "utf8"),
);
const { grid } = fixture;

test("shared row-major centers and indices", () => {
  for (const item of fixture.centers) {
    assert.deepEqual(indexToRowCol(grid, item.index), [item.row, item.col]);
    assert.equal(rowColToIndex(grid, item.row, item.col), item.index);
    const [xKm, yKm] = centerKm(grid, item.row, item.col);
    assert.ok(Math.abs(xKm - item.x_km) < 1e-12);
    assert.ok(Math.abs(yKm - item.y_km) < 1e-12);
  }
});

test("every grid center maps back to its row-major cell", () => {
  for (let row = 0; row < grid.rows; row += 1) {
    for (let col = 0; col < grid.cols; col += 1) {
      const [xKm, yKm] = centerKm(grid, row, col);
      assert.equal(pointToCell(grid, xKm, yKm), rowColToIndex(grid, row, col));
    }
  }
});

test("shared neighbor lists", () => {
  for (const item of fixture.neighbors) {
    assert.deepEqual(neighbors(grid, item.row, item.col), item.indices);
  }
});

test("shared point assignment, bounds, and edge tie-break", () => {
  for (const item of fixture.points) {
    assert.equal(pointToCell(grid, item.x_km, item.y_km), item.index);
  }
});

test("shared pointy-top vertices", () => {
  const vertices = verticesKm(grid, 0, 0);
  vertices.forEach((point, index) => {
    assert.ok(Math.abs(point[0] - fixture.first_cell_vertices_km[index][0]) < 1e-12);
    assert.ok(Math.abs(point[1] - fixture.first_cell_vertices_km[index][1]) < 1e-12);
  });
});
