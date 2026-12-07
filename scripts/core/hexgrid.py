"""Deterministic pointy-top odd-r hex grid geometry."""

from __future__ import annotations

import math
from dataclasses import dataclass


@dataclass(frozen=True)
class HexGrid:
    radius_km: float
    cols: int
    rows: int

    def __post_init__(self) -> None:
        if (
            type(self.radius_km) not in (int, float)
            or not math.isfinite(self.radius_km)
            or self.radius_km <= 0
        ):
            raise ValueError("radius_km deve essere positivo e finito")
        if type(self.cols) is not int or self.cols <= 0:
            raise ValueError("cols deve essere un intero positivo")
        if type(self.rows) is not int or self.rows <= 0:
            raise ValueError("rows deve essere un intero positivo")

    @property
    def cell_count(self) -> int:
        return self.cols * self.rows

    @property
    def horizontal_step_km(self) -> float:
        return math.sqrt(3) * self.radius_km

    def index(self, row: int, col: int) -> int:
        if not 0 <= row < self.rows or not 0 <= col < self.cols:
            raise IndexError(f"cella fuori griglia: riga {row}, colonna {col}")
        return row * self.cols + col

    def row_col(self, index: int) -> tuple[int, int]:
        if type(index) is not int or not 0 <= index < self.cell_count:
            raise IndexError(f"indice fuori griglia: {index}")
        return divmod(index, self.cols)

    def center_km(self, row: int, col: int) -> tuple[float, float]:
        self.index(row, col)
        x = self.horizontal_step_km * (col + 0.5 * (row % 2))
        y = 1.5 * self.radius_km * row
        return x, y

    def vertices_km(self, row: int, col: int) -> tuple[tuple[float, float], ...]:
        center_x, center_y = self.center_km(row, col)
        radius = self.radius_km
        half_width = self.horizontal_step_km / 2
        return (
            (center_x, center_y - radius),
            (center_x + half_width, center_y - radius / 2),
            (center_x + half_width, center_y + radius / 2),
            (center_x, center_y + radius),
            (center_x - half_width, center_y + radius / 2),
            (center_x - half_width, center_y - radius / 2),
        )

    def neighbors(self, row: int, col: int) -> tuple[int, ...]:
        self.index(row, col)
        if row % 2:
            candidates = (
                (row - 1, col),
                (row - 1, col + 1),
                (row, col - 1),
                (row, col + 1),
                (row + 1, col),
                (row + 1, col + 1),
            )
        else:
            candidates = (
                (row - 1, col - 1),
                (row - 1, col),
                (row, col - 1),
                (row, col + 1),
                (row + 1, col - 1),
                (row + 1, col),
            )
        return tuple(
            self.index(neighbor_row, neighbor_col)
            for neighbor_row, neighbor_col in candidates
            if 0 <= neighbor_row < self.rows and 0 <= neighbor_col < self.cols
        )

    def point_to_cell(self, x_km: float, y_km: float) -> int | None:
        if not math.isfinite(x_km) or not math.isfinite(y_km):
            raise ValueError("coordinate del punto non finite")

        row_step = 1.5 * self.radius_km
        approximate_row = math.floor(y_km / row_step)
        epsilon = 1e-10 * max(1.0, self.radius_km)
        matching: list[int] = []
        for row in range(approximate_row - 1, approximate_row + 3):
            if not 0 <= row < self.rows:
                continue
            col_position = (
                x_km / self.horizontal_step_km - 0.5 * (row % 2)
            )
            approximate_col = math.floor(col_position)
            for col in range(approximate_col - 1, approximate_col + 2):
                if not 0 <= col < self.cols:
                    continue
                center_x, center_y = self.center_km(row, col)
                delta_x = abs(x_km - center_x)
                delta_y = abs(y_km - center_y)
                if (
                    delta_x <= self.horizontal_step_km / 2 + epsilon
                    and delta_y <= self.radius_km - delta_x / math.sqrt(3) + epsilon
                ):
                    matching.append(self.index(row, col))
        return min(matching) if matching else None
