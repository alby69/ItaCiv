import json
import unittest
from pathlib import Path

from scripts.core.hexgrid import HexGrid


FIXTURE_PATH = Path(__file__).parent / "fixtures/hex_cases.json"


class HexGridTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.fixture = json.loads(FIXTURE_PATH.read_text(encoding="utf-8"))
        cls.grid = HexGrid(**cls.fixture["grid"])

    def test_shared_center_and_row_major_fixtures(self):
        for case in self.fixture["centers"]:
            with self.subTest(case=case):
                row, col = self.grid.row_col(case["index"])
                self.assertEqual((row, col), (case["row"], case["col"]))
                self.assertEqual(self.grid.index(row, col), case["index"])
                center_x, center_y = self.grid.center_km(row, col)
                self.assertAlmostEqual(center_x, case["x_km"], places=12)
                self.assertAlmostEqual(center_y, case["y_km"], places=12)

    def test_every_grid_center_round_trips_to_its_cell(self):
        for row in range(self.grid.rows):
            for col in range(self.grid.cols):
                with self.subTest(row=row, col=col):
                    center_x, center_y = self.grid.center_km(row, col)
                    self.assertEqual(
                        self.grid.point_to_cell(center_x, center_y),
                        self.grid.index(row, col),
                    )

    def test_shared_neighbor_fixtures(self):
        for case in self.fixture["neighbors"]:
            with self.subTest(case=case):
                self.assertEqual(
                    self.grid.neighbors(case["row"], case["col"]),
                    tuple(case["indices"]),
                )

    def test_shared_point_assignment_and_edge_tie(self):
        for case in self.fixture["points"]:
            with self.subTest(case=case):
                self.assertEqual(
                    self.grid.point_to_cell(case["x_km"], case["y_km"]),
                    case["index"],
                )

    def test_shared_hex_vertices(self):
        vertices = self.grid.vertices_km(0, 0)
        expected = self.fixture["first_cell_vertices_km"]
        for actual_point, expected_point in zip(vertices, expected):
            self.assertAlmostEqual(actual_point[0], expected_point[0], places=12)
            self.assertAlmostEqual(actual_point[1], expected_point[1], places=12)

    def test_invalid_dimensions_and_indices_are_rejected(self):
        with self.assertRaises(ValueError):
            HexGrid(radius_km=0, cols=1, rows=1)
        with self.assertRaises(IndexError):
            self.grid.row_col(self.grid.cell_count)


if __name__ == "__main__":
    unittest.main()
