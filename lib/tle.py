"""Fetch and cache TLEs from CelesTrak, and load only the satellites we care
about (matched by NORAD catalog number) into Skyfield EarthSatellite objects.
"""

from __future__ import annotations

import logging
import time
from pathlib import Path

import requests
from skyfield.api import EarthSatellite, load

log = logging.getLogger(__name__)


def fetch_tle_text(url: str, cache_file: Path, max_cache_age_hours: float) -> str:
    """Return raw TLE text, fetching fresh data if the cache is missing/stale.

    Falls back to whatever is in the cache (even if stale) if the network
    fetch fails, so a morning cron run with a flaky connection still prints
    something rather than crashing outright.
    """
    cache_is_fresh = (
        cache_file.exists()
        and (time.time() - cache_file.stat().st_mtime) < max_cache_age_hours * 3600
    )
    if cache_is_fresh:
        log.info("Using cached TLE data (%s)", cache_file)
        return cache_file.read_text()

    try:
        log.info("Fetching fresh TLE data from %s", url)
        resp = requests.get(url, timeout=30)
        resp.raise_for_status()
        text = resp.text
        if not text.strip():
            raise ValueError("CelesTrak returned an empty response")
        cache_file.write_text(text)
        return text
    except Exception:
        if cache_file.exists():
            log.warning(
                "TLE fetch failed, falling back to stale cache (%s)",
                cache_file,
                exc_info=True,
            )
            return cache_file.read_text()
        raise


def parse_tle_by_norad_id(text: str) -> dict[int, tuple[str, str, str]]:
    """Parse 3-line TLE text into {norad_id: (name, line1, line2)}."""
    lines = [l.rstrip("\n") for l in text.splitlines() if l.strip()]
    result: dict[int, tuple[str, str, str]] = {}
    i = 0
    while i < len(lines):
        name = lines[i].strip()
        if i + 2 >= len(lines) or not lines[i + 1].startswith("1 "):
            i += 1
            continue
        line1, line2 = lines[i + 1], lines[i + 2]
        try:
            norad_id = int(line1[2:7])
        except ValueError:
            i += 3
            continue
        result[norad_id] = (name, line1, line2)
        i += 3
    return result


def load_satellites(
    satellite_config: list[dict], tle_by_norad_id: dict[int, tuple[str, str, str]]
) -> tuple[list[tuple[dict, EarthSatellite]], list[dict]]:
    """Match configured satellites against parsed TLE data.

    Returns (matched, missing) where matched is a list of
    (config_entry, EarthSatellite) and missing is the list of config entries
    whose norad_id wasn't found in the current TLE set.
    """
    ts = load.timescale()
    matched: list[tuple[dict, EarthSatellite]] = []
    missing: list[dict] = []
    for entry in satellite_config:
        norad_id = entry["norad_id"]
        tle = tle_by_norad_id.get(norad_id)
        if tle is None:
            missing.append(entry)
            continue
        name, line1, line2 = tle
        sat = EarthSatellite(line1, line2, name, ts)
        matched.append((entry, sat))
    return matched, missing
