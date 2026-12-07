const SQRT3 = Math.sqrt(3);

function assertGrid(grid) {
  if (!Number.isFinite(grid.radius_km) || grid.radius_km <= 0) {
    throw new RangeError("radius_km must be positive and finite");
  }
  if (!Number.isInteger(grid.cols) || grid.cols <= 0) {
    throw new RangeError("cols must be a positive integer");
  }
  if (!Number.isInteger(grid.rows) || grid.rows <= 0) {
    throw new RangeError("rows must be a positive integer");
  }
}

export function rowColToIndex(grid, row, col) {
  assertGrid(grid);
  if (!Number.isInteger(row) || !Number.isInteger(col)
      || row < 0 || row >= grid.rows || col < 0 || col >= grid.cols) {
    throw new RangeError(`cell outside grid: row ${row}, column ${col}`);
  }
  return row * grid.cols + col;
}

export function indexToRowCol(grid, index) {
  assertGrid(grid);
  if (!Number.isInteger(index) || index < 0 || index >= grid.cols * grid.rows) {
    throw new RangeError(`index outside grid: ${index}`);
  }
  return [Math.floor(index / grid.cols), index % grid.cols];
}

export function centerKm(grid, row, col) {
  rowColToIndex(grid, row, col);
  const step = SQRT3 * grid.radius_km;
  return [
    step * (col + 0.5 * (row % 2)),
    1.5 * grid.radius_km * row,
  ];
}

export function verticesKm(grid, row, col) {
  const [x, y] = centerKm(grid, row, col);
  const radius = grid.radius_km;
  const halfWidth = SQRT3 * radius / 2;
  return [
    [x, y - radius],
    [x + halfWidth, y - radius / 2],
    [x + halfWidth, y + radius / 2],
    [x, y + radius],
    [x - halfWidth, y + radius / 2],
    [x - halfWidth, y - radius / 2],
  ];
}

export function neighbors(grid, row, col) {
  rowColToIndex(grid, row, col);
  const candidates = row % 2
    ? [[row - 1, col], [row - 1, col + 1], [row, col - 1],
      [row, col + 1], [row + 1, col], [row + 1, col + 1]]
    : [[row - 1, col - 1], [row - 1, col], [row, col - 1],
      [row, col + 1], [row + 1, col - 1], [row + 1, col]];
  return candidates
    .filter(([neighborRow, neighborCol]) => (
      neighborRow >= 0 && neighborRow < grid.rows
      && neighborCol >= 0 && neighborCol < grid.cols
    ))
    .map(([neighborRow, neighborCol]) => rowColToIndex(grid, neighborRow, neighborCol));
}

export function pointToCell(grid, xKm, yKm) {
  assertGrid(grid);
  if (!Number.isFinite(xKm) || !Number.isFinite(yKm)) {
    throw new RangeError("point coordinates must be finite");
  }
  const rowStep = 1.5 * grid.radius_km;
  const approximateRow = Math.floor(yKm / rowStep);
  const epsilon = 1e-10 * Math.max(1, grid.radius_km);
  const matches = [];
  for (let row = approximateRow - 1; row < approximateRow + 3; row += 1) {
    if (row < 0 || row >= grid.rows) continue;
    const columnPosition = xKm / (SQRT3 * grid.radius_km) - 0.5 * (row % 2);
    const approximateCol = Math.floor(columnPosition);
    for (let col = approximateCol - 1; col <= approximateCol + 1; col += 1) {
      if (col < 0 || col >= grid.cols) continue;
      const [centerX, centerY] = centerKm(grid, row, col);
      const deltaX = Math.abs(xKm - centerX);
      const deltaY = Math.abs(yKm - centerY);
      if (
        deltaX <= SQRT3 * grid.radius_km / 2 + epsilon
        && deltaY <= grid.radius_km - deltaX / SQRT3 + epsilon
      ) {
        matches.push(row * grid.cols + col);
      }
    }
  }
  return matches.length ? Math.min(...matches) : null;
}
