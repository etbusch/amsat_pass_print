"""Compute satellite passes over a ground station using Skyfield."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timedelta

from skyfield.api import EarthSatellite, wgs84
from skyfield.timelib import Time, Timescale

COMPASS_POINTS = [
    "N", "NNE", "NE", "ENE", "E", "ESE", "SE", "SSE",
    "S", "SSW", "SW", "WSW", "W", "WNW", "NW", "NNW",
]


def azimuth_to_compass(azimuth_deg: float) -> str:
    idx = round(azimuth_deg / 22.5) % 16
    return COMPASS_POINTS[idx]


@dataclass
class Pass:
    satellite_name: str
    mode: str
    uplink: str
    downlink: str
    aos: datetime  # rise, at min_horizon_deg
    aos_azimuth_deg: float
    max_el_time: datetime
    max_elevation_deg: float
    max_el_azimuth_deg: float
    los: datetime  # set, at min_horizon_deg
    los_azimuth_deg: float

    @property
    def duration(self) -> timedelta:
        return self.los - self.aos


def find_passes_for_satellite(
    ts: Timescale,
    sat: EarthSatellite,
    satellite_name: str,
    mode: str,
    uplink: str,
    downlink: str,
    observer,
    t0: Time,
    t1: Time,
    min_horizon_deg: float,
) -> list[Pass]:
    """Find all rise/culminate/set events for one satellite in [t0, t1]."""
    difference = sat - observer
    times, events = sat.find_events(
        observer, t0, t1, altitude_degrees=min_horizon_deg
    )

    passes: list[Pass] = []
    current_aos = None
    current_aos_az = None
    current_max_el = None
    current_max_el_az = None
    current_max_el_time = None

    for t, event in zip(times, events):
        alt, az, _ = difference.at(t).altaz()
        if event == 0:  # rise
            current_aos = t
            current_aos_az = az.degrees
            current_max_el = alt.degrees
            current_max_el_az = az.degrees
            current_max_el_time = t
        elif event == 1:  # culminate
            if current_aos is None:
                # We started mid-pass (satellite already up when t0 hit);
                # treat culmination as the effective start so we still report
                # something sensible instead of dropping the pass.
                current_aos = t
                current_aos_az = az.degrees
            current_max_el = alt.degrees
            current_max_el_az = az.degrees
            current_max_el_time = t
        elif event == 2:  # set
            if current_aos is None:
                # We only saw the satellite setting (it rose before t0);
                # skip it rather than report a bogus zero-duration pass.
                continue
            effective_max_el_time = (
                current_max_el_time if current_max_el_time is not None else t
            )
            passes.append(
                Pass(
                    satellite_name=satellite_name,
                    mode=mode,
                    uplink=uplink,
                    downlink=downlink,
                    aos=current_aos.utc_datetime(),
                    aos_azimuth_deg=current_aos_az,
                    max_el_time=effective_max_el_time.utc_datetime(),
                    max_elevation_deg=current_max_el if current_max_el is not None else alt.degrees,
                    max_el_azimuth_deg=current_max_el_az if current_max_el_az is not None else az.degrees,
                    los=t.utc_datetime(),
                    los_azimuth_deg=az.degrees,
                )
            )
            current_aos = None
            current_aos_az = None
            current_max_el = None
            current_max_el_az = None
            current_max_el_time = None

    return passes


def find_all_passes(
    ts: Timescale,
    matched_satellites: list[tuple[dict, EarthSatellite]],
    latitude_deg: float,
    longitude_deg: float,
    elevation_m: float,
    t0: Time,
    t1: Time,
    min_horizon_deg: float,
) -> list[Pass]:
    """Find every pass for the given satellites within [t0, t1]."""
    observer = wgs84.latlon(latitude_deg, longitude_deg, elevation_m)

    all_passes: list[Pass] = []
    for entry, sat in matched_satellites:
        try:
            all_passes.extend(
                find_passes_for_satellite(
                    ts,
                    sat,
                    entry["name"],
                    entry.get("mode", ""),
                    entry.get("uplink", ""),
                    entry.get("downlink", ""),
                    observer,
                    t0,
                    t1,
                    min_horizon_deg,
                )
            )
        except Exception:
            # One bad/decayed TLE shouldn't take down the whole report.
            import logging

            logging.getLogger(__name__).warning(
                "Skipping %s due to an error computing passes", entry["name"], exc_info=True
            )

    all_passes.sort(key=lambda p: p.aos)
    return all_passes
