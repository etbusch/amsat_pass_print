#!/usr/bin/env python3
"""Print today's amateur radio satellite passes on the TM-H6000V receipt printer.

Intended to run once a morning via cron. See README.md for setup, including
the crontab line and how to fill in config.yaml.

Usage:
  python print_passes.py            # fetch TLEs, compute passes, print them
  python print_passes.py --dry-run  # print the report to stdout instead of
                                     # sending it to the printer (useful for
                                     # testing config.yaml / cron output)

  # Prep several slips ahead of time for a rover trip, one per stop:
  python print_passes.py --date 2026-08-15 --grid-square DM04 --dry-run
  python print_passes.py --date 2026-08-16 --grid-square DM12jr --dry-run
"""

from __future__ import annotations

import argparse
import logging
import sys
from datetime import date, datetime, timedelta
from pathlib import Path

import yaml
from skyfield.api import load

sys.path.insert(0, str(Path(__file__).resolve().parent))

from lib.grid import maidenhead_to_latlon
from lib.passes import find_all_passes
from lib.printer import format_report_lines, print_report
from lib.tle import fetch_tle_text, load_satellites, parse_tle_by_norad_id

BASE_DIR = Path(__file__).resolve().parent


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--config", default=str(BASE_DIR / "config.yaml"), help="Path to config.yaml"
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="Print the report to stdout instead of sending it to the printer",
    )
    parser.add_argument(
        "-v", "--verbose", action="store_true", help="Enable debug logging"
    )
    parser.add_argument(
        "--grid-square",
        help="Override config.yaml's location.grid_square for this run only "
        "(e.g. to prep a slip for a rover stop before you leave)",
    )
    parser.add_argument(
        "--date",
        help="Generate the report for this calendar date (YYYY-MM-DD, your "
        "system's local timezone) instead of the next "
        "pass_prediction.hours_ahead from right now. Covers the full local "
        "day (00:00-24:00) for that date, so a batch of these ahead of a "
        "rover trip covers each planned day/location.",
    )
    args = parser.parse_args()

    logging.basicConfig(
        level=logging.DEBUG if args.verbose else logging.INFO,
        format="%(asctime)s %(levelname)s %(name)s: %(message)s",
        force=True,  # python-escpos installs its own root handler on import
    )
    log = logging.getLogger("print_passes")

    config_path = Path(args.config)
    config = yaml.safe_load(config_path.read_text())

    grid_square = args.grid_square or config["location"]["grid_square"]
    if grid_square == "SET_ME":
        log.error(
            "config.yaml still has location.grid_square set to the placeholder "
            "'SET_ME'. Edit config.yaml with your actual grid square (or pass "
            "--grid-square) before running this for real."
        )
        return 1

    lat, lon = maidenhead_to_latlon(grid_square)
    elevation_m = config["location"].get("elevation_m", 0)
    log.info("Station location: grid=%s -> lat=%.4f lon=%.4f", grid_square, lat, lon)

    tle_cfg = config["tle"]
    cache_file = BASE_DIR / tle_cfg["cache_file"]
    tle_text = fetch_tle_text(
        tle_cfg["celestrak_group_url"], cache_file, tle_cfg["max_cache_age_hours"]
    )
    tle_by_norad_id = parse_tle_by_norad_id(tle_text)

    matched, missing = load_satellites(config["satellites"], tle_by_norad_id)
    for entry in missing:
        log.warning(
            "No current TLE for %s (norad_id=%s) -- skipping",
            entry["name"],
            entry["norad_id"],
        )
    if not matched:
        log.error("No configured satellites matched any TLE data; nothing to report.")
        return 1

    ts = load.timescale()
    pred_cfg = config["pass_prediction"]

    if args.date:
        report_day = date.fromisoformat(args.date)
        next_day = report_day + timedelta(days=1)
        # Resolve each boundary's own local UTC offset independently (rather
        # than adding a day to an already-resolved aware datetime), so a
        # rover date on the other side of a DST transition from "today"
        # still gets the correct offset/timezone abbreviation.
        window_start = datetime(report_day.year, report_day.month, report_day.day).astimezone()
        window_end = datetime(next_day.year, next_day.month, next_day.day).astimezone()
        log.info(
            "Using explicit date %s -> full local day window %s to %s",
            args.date,
            window_start,
            window_end,
        )
    else:
        window_start = datetime.now().astimezone()
        window_end = window_start + timedelta(hours=pred_cfg["hours_ahead"])
    report_date = window_start
    t0 = ts.from_datetime(window_start)
    t1 = ts.from_datetime(window_end)

    all_passes = find_all_passes(
        ts,
        matched,
        latitude_deg=lat,
        longitude_deg=lon,
        elevation_m=elevation_m,
        t0=t0,
        t1=t1,
        min_horizon_deg=pred_cfg.get("min_horizon_deg", 0),
    )

    min_report_el = pred_cfg["min_max_elevation_deg"]
    reportable_passes = [p for p in all_passes if p.max_elevation_deg >= min_report_el]
    log.info(
        "Found %d total pass(es), %d meet the %.0f deg reporting threshold",
        len(all_passes),
        len(reportable_passes),
        min_report_el,
    )

    printer_cfg = config["printer"]
    highlight_min_el = pred_cfg.get("highlight_min_elevation_deg")
    highlight_style = printer_cfg.get("highlight_style", "bold")
    if args.dry_run:
        for line in format_report_lines(
            reportable_passes,
            printer_cfg["columns"],
            report_date,
            highlight_min_el,
            grid_square,
            window_end,
        ):
            # Approximate the real printer's styling in the terminal: bold
            # for header/highlight text, reverse-video if highlight_style is
            # "invert", underline as a stand-in for the title's double-height
            # (a real terminal can't grow text height, so this is just a
            # visual hint that it's the masthead banner on the real printer).
            codes = []
            if line.header or (line.highlight and highlight_style == "bold"):
                codes.append("1")
            if line.highlight and highlight_style == "invert":
                codes.append("7")
            if line.title:
                codes.append("4")
            text = f"\033[{';'.join(codes)}m{line.text}\033[0m" if codes else line.text
            print(text)
    else:
        print_report(
            reportable_passes,
            columns=printer_cfg["columns"],
            host=printer_cfg["host"],
            port=printer_cfg["port"],
            cut_after=printer_cfg.get("cut_after", True),
            font=printer_cfg.get("font", "b"),
            highlight_min_elevation_deg=highlight_min_el,
            highlight_style=highlight_style,
            beep_after=printer_cfg.get("beep_after", True),
            beep_times=printer_cfg.get("beep_times", 2),
            beep_duration=printer_cfg.get("beep_duration", 4),
            report_date=report_date,
            grid_square=grid_square,
            window_end=window_end,
        )
        log.info("Report sent to printer at %s", printer_cfg["host"])

    return 0


if __name__ == "__main__":
    sys.exit(main())
