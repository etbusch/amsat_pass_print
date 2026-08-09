"""Maidenhead grid square <-> latitude/longitude conversion.

Only the subset needed for this project: turning a station's grid locator
into a (lat, lon) pair to hand to Skyfield. Supports 2/4/6-character grids;
returns the center of the smallest square the input specifies.
"""

from __future__ import annotations

UPPER_A = ord("A")


def maidenhead_to_latlon(grid: str) -> tuple[float, float]:
    """Convert a Maidenhead grid locator to (latitude, longitude) in degrees.

    Precision improves with more characters:
      4 chars (e.g. "FN20")   -> center of a 2deg x 1deg field, ~breaks down to
                                  about +/-1deg lon / +/-0.5deg lat of true position
      6 chars (e.g. "FN20wa") -> center of a 5min x 2.5min subsquare, ~+/-2.5min
                                  lon / +/-1.25min lat -- plenty precise for pass
                                  prediction (a few km at most).
    """
    grid = grid.strip()
    if len(grid) not in (2, 4, 6, 8):
        raise ValueError(
            f"Grid square {grid!r} must have an even length of 2, 4, 6, or 8 "
            "characters (e.g. 'FN20' or 'FN20wa')"
        )
    grid_upper = grid.upper()

    # Field: A-R, 20deg lon x 10deg lat per cell.
    lon = (ord(grid_upper[0]) - UPPER_A) * 20.0 - 180.0
    lat = (ord(grid_upper[1]) - UPPER_A) * 10.0 - 90.0
    lon_size, lat_size = 20.0, 10.0

    if len(grid) >= 4:
        # Square: 0-9, 2deg lon x 1deg lat per cell.
        lon += int(grid[2]) * 2.0
        lat += int(grid[3]) * 1.0
        lon_size, lat_size = 2.0, 1.0

    if len(grid) >= 6:
        # Subsquare: a-x (case-insensitive input, lowercase expected), 5min
        # lon x 2.5min lat per cell.
        lon += (ord(grid_upper[4]) - UPPER_A) * (5.0 / 60.0)
        lat += (ord(grid_upper[5]) - UPPER_A) * (2.5 / 60.0)
        lon_size, lat_size = 5.0 / 60.0, 2.5 / 60.0

    if len(grid) == 8:
        # Extended square: 0-9, 30sec lon x 15sec lat per cell.
        lon += int(grid[6]) * (30.0 / 3600.0)
        lat += int(grid[7]) * (15.0 / 3600.0)
        lon_size, lat_size = 30.0 / 3600.0, 15.0 / 3600.0

    # Center of the smallest resolved cell.
    lon += lon_size / 2.0
    lat += lat_size / 2.0
    return lat, lon
