"""Tile validation and elapsed travel in native map coordinates."""
from dataclasses import dataclass
from math import dist

import transitable


SPEED = 6  # tiles per second


@dataclass
class Walk:
    path: tuple
    started: float
    deadline: float
    interaction: tuple | None = None
    timer: object = None

    def remaining(self, now):
        """Rebuild the uncompleted portion for an observer joining mid-walk."""
        travelled = max(0, now - self.started) * SPEED
        for i, (a, b) in enumerate(zip(self.path, self.path[1:])):
            length = dist(a, b)
            if travelled < length:
                point = tuple(x + (y - x) * travelled / length for x, y in zip(a, b))
                return point, self.path[i + 1:]
            travelled -= length
        return self.path[-1], ()


def trace(stage, path):
    """Validate every segment and reserve its footprint, including diagonal corners."""
    cells = {path[0]}
    length = 0
    for a, b in zip(path, path[1:]):
        if a == b or not transitable.se_pisa(stage, *b):
            return None
        length += dist(a, b)
        if length > 256 or not transitable.linea_libre(stage, a, b):
            return None
        previous = a
        for x, y in transitable._linea(a, b):
            px, py = previous
            if x != px and y != py:
                cells.update(((px, y), (x, py)))
            cells.add((x, y))
            previous = x, y
    return length, cells
