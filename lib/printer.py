"""Render a pass report and send it to the TM-H6000V via raw ESC/POS.

Uses python-escpos's Network printer class the same way the existing
/home/eric/workspace/epson/printimage.py script does (raw ESC/POS over TCP,
default port 9100) rather than Epson's ePOS-Print XML/HTTP interface -- both
work with this printer, but this keeps a single, already-proven code path.
"""

from __future__ import annotations

import logging
from datetime import datetime, timedelta
from typing import NamedTuple

from escpos.printer import Network

from .passes import Pass, azimuth_to_compass

log = logging.getLogger(__name__)

HIGHLIGHT_STYLES = ("bold", "invert", "none")


class Line(NamedTuple):
    text: str
    header: bool = False  # part of the masthead block (bold)
    title: bool = False  # the masthead's banner text (printed double-height)
    highlight: bool = False  # a pass meeting the highlight elevation threshold


def format_duration(seconds: float) -> str:
    total = int(round(seconds))
    minutes, secs = divmod(total, 60)
    return f"{minutes}m{secs:02d}s"


def format_time_range(start: datetime, end: datetime) -> str:
    """Render the report's time window with its timezone abbreviation.

    Full local calendar days show as "00:00-24:00" rather than the
    technically-correct-but-confusing "00:00-00:00"; anything else that
    crosses midnight gets a "+1" suffix on the end time.
    """
    tz = start.strftime("%Z")
    if start.hour == 0 and start.minute == 0 and (end - start) >= timedelta(hours=24):
        return f"00:00-24:00 {tz}".strip()
    end_str = end.strftime("%H:%M")
    if end.date() != start.date():
        end_str += "+1"
    return f"{start.strftime('%H:%M')}-{end_str} {tz}".strip()


def _right_justify(left: str, right: str, columns: int) -> str:
    """Pack `left` and `right` onto one line, right-aligning `right`.

    Truncates `left` if there isn't room, always keeping `right` intact.
    """
    space_for_left = columns - len(right) - 1  # 1-space gap minimum
    if space_for_left < 0:
        return right[:columns]
    if len(left) > space_for_left:
        left = left[: max(space_for_left - 1, 0)] + "…" if space_for_left > 0 else ""
    return left + " " * (columns - len(left) - len(right)) + right


def format_report_lines(
    passes: list[Pass],
    columns: int,
    report_date: datetime,
    highlight_min_elevation_deg: float | None = None,
    grid_square: str | None = None,
    window_end: datetime | None = None,
) -> list[Line]:
    """Build the report as a list of `Line`s.

    Kept separate from the printer I/O so it's easy to test/preview by just
    printing these lines to stdout. Each pass is rendered as:
        <name>                              <max el> <dir>
        <mode>
        UL <uplink>          (or "UL/DL <freq>" if simplex)
        DL <downlink>
        AOS <time> <dir>   LOS <time> <dir>  <duration>
        ------------------------------------------------
    All lines of a pass are flagged `highlight` when its max elevation is at
    or above `highlight_min_elevation_deg`, so the passes worth rushing
    outside for can be styled distinctly (bold/invert -- print_report decides
    how) on the printed receipt.

    `grid_square` is printed in the header when given, so slips prepared
    ahead of time for different rover stops/dates stay easy to tell apart.
    `window_end`, if given along with `report_date` as the window start,
    prints the report's time range and timezone in the header.
    """
    rule = "=" * columns
    lines: list[Line] = []
    title = "SATELLITE PASSES"
    date_str = report_date.strftime("%A %Y-%m-%d")
    lines.append(Line(rule, header=True))
    lines.append(Line(title.center(columns), header=True, title=True))
    lines.append(Line(date_str.center(columns), header=True))
    if grid_square:
        lines.append(Line(f"grid {grid_square}".center(columns), header=True))
    if window_end is not None:
        lines.append(
            Line(format_time_range(report_date, window_end).center(columns), header=True)
        )
    lines.append(Line(rule, header=True))

    if not passes:
        lines.append(Line(""))
        lines.append(Line("No passes above the elevation".center(columns)))
        lines.append(Line("threshold in the window.".center(columns)))
        lines.append(Line(""))
        return lines

    for p in passes:
        aos_local = p.aos.astimezone()
        los_local = p.los.astimezone()
        highlight = (
            highlight_min_elevation_deg is not None
            and p.max_elevation_deg >= highlight_min_elevation_deg
        )

        max_el_str = f"{p.max_elevation_deg:.0f}° {azimuth_to_compass(p.max_el_azimuth_deg)}"
        lines.append(
            Line(_right_justify(p.satellite_name, max_el_str, columns), highlight=highlight)
        )
        if p.mode:
            lines.append(Line(p.mode[:columns], highlight=highlight))
        if p.uplink and p.uplink == p.downlink:
            # Simplex (same frequency both ways, common for APRS digipeaters).
            lines.append(Line(f"UL/DL {p.uplink}"[:columns], highlight=highlight))
        else:
            if p.uplink:
                lines.append(Line(f"UL {p.uplink}"[:columns], highlight=highlight))
            if p.downlink:
                lines.append(Line(f"DL {p.downlink}"[:columns], highlight=highlight))
        lines.append(
            Line(
                f"AOS {aos_local.strftime('%H:%M')} {azimuth_to_compass(p.aos_azimuth_deg):<3s} "
                f"LOS {los_local.strftime('%H:%M')} {azimuth_to_compass(p.los_azimuth_deg):<3s} "
                f"{format_duration(p.duration.total_seconds())}",
                highlight=highlight,
            )
        )
        lines.append(Line("-" * columns))

    return lines


def print_report(
    passes: list[Pass],
    columns: int,
    host: str,
    port: int,
    cut_after: bool,
    font: str = "b",
    highlight_min_elevation_deg: float | None = None,
    highlight_style: str = "bold",
    beep_after: bool = True,
    beep_times: int = 2,
    beep_duration: int = 4,
    report_date: datetime | None = None,
    grid_square: str | None = None,
    window_end: datetime | None = None,
) -> None:
    if highlight_style not in HIGHLIGHT_STYLES:
        raise ValueError(f"highlight_style must be one of {HIGHLIGHT_STYLES}")

    lines = format_report_lines(
        passes,
        columns,
        report_date or datetime.now(),
        highlight_min_elevation_deg,
        grid_square,
        window_end,
    )

    log.info("Connecting to printer at %s:%s", host, port)
    printer = Network(host, port=port, timeout=10)
    try:
        printer.set(align="left", font=font)
        current_bold = False
        current_invert = False
        for line in lines:
            if line.title:
                # ESC/POS's double-height command (GS ! via set(double_height=))
                # resets bold/font as a side effect, so isolate the title
                # transition and restore state immediately after.
                printer.set(font=font, bold=True, double_height=True)
                printer.text(line.text + "\n")
                printer.set(font=font, normal_textsize=True)
                current_bold = False  # cleared by the size reset above
                continue

            want_bold = line.header or (line.highlight and highlight_style == "bold")
            want_invert = line.highlight and highlight_style == "invert"
            if want_bold != current_bold:
                printer.set(bold=want_bold)
                current_bold = want_bold
            if want_invert != current_invert:
                printer.set(invert=want_invert)
                current_invert = want_invert
            printer.text(line.text + "\n")

        if current_bold:
            printer.set(bold=False)
        if current_invert:
            printer.set(invert=False)
        printer.text("\n")
        if cut_after:
            printer.cut()
        if beep_after:
            printer.buzzer(times=beep_times, duration=beep_duration)
    finally:
        printer.close()
