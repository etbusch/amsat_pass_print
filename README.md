# Satellite Pass Printer

Prints today's amateur radio satellite passes — AOS/LOS times, max elevation,
frequencies, and mode — on a networked ESC/POS receipt printer. Point it at a
grid square, wire it into cron, and get a paper slip on your desk every
morning to plan your day!

![License: BSD 3-Clause](https://img.shields.io/badge/license-BSD--3--Clause-blue.svg)

## Example output

```
========================================================
                    SATELLITE PASSES
                  Saturday 2026-08-08
                      grid FN20kk
                   22:42-10:42+1 EDT
========================================================
JO-97 (JY1SAT)                                   86° WSW
Linear U/v
UL 435.100-435.120
DL 145.855-145.875
AOS 22:47 SSE LOS 22:58 NNW 10m56s
--------------------------------------------------------
RS-44                                              40° E
Linear V/u
UL 145.935-145.995
DL 435.610-435.670
AOS 00:04 SSE LOS 00:23 NNE 18m57s
--------------------------------------------------------
```

On the physical receipt, the masthead prints double-height and passes at/above
a configurable elevation get bolded (or inverted, white-on-black — your
choice) so the ones worth rushing outside for stand out.

## Features

- **Fresh TLEs every run** — pulls the current amateur-satellite TLE set from
  CelesTrak, with a local cache so a flaky connection doesn't break your
  morning report.
- **Real pass geometry** — AOS/LOS times, max elevation, and compass
  direction, computed with [Skyfield](https://rhodesmill.org/skyfield/) from
  your Maidenhead grid square.
- **Frequencies included** — uplink/downlink (and CTCSS tone, where needed)
  per satellite, sourced from AMSAT's live status tables, so you don't need a
  second lookup to program a radio.
- **Configurable satellite list** — track exactly the birds you care about by
  NORAD catalog number; ships with a starter list spanning FM repeaters,
  linear transponders, and digipeaters.
- **Printer-native output** — talks raw ESC/POS to the printer over the
  network (no drivers, no OS print queue), with condensed font, bold/invert
  highlighting for good passes, and an optional buzzer when the job's done.
- **Rover-friendly** — override the date and grid square from the command
  line to batch-print slips for multiple stops ahead of a trip.

## Requirements

- A network-connected ESC/POS receipt printer (built against an Epson
  TM-H6000V; anything `python-escpos`'s `Network` class talks to should work).
- Python 3.10+ and [pipenv](https://pipenv.pypa.io/).
- Outbound internet access to CelesTrak (`celestrak.org`) for TLE updates.

## Installation

Clone the repo and place it in a convenient location, like `/opt`.

```
pipenv install
```

## Configuration

Copy the template and edit it — `config.yaml` is gitignored (it'll hold your
grid square, i.e. your approximate location, so it's not meant to be
committed):

```
cp config.example.yaml config.yaml
```

| Section | What it controls |
|---|---|
| `location` | Your Maidenhead grid square and elevation |
| `pass_prediction` | Elevation cutoffs, lookahead window, highlight threshold |
| `tle` | Where TLEs come from and how long the cache is trusted |
| `printer` | Host/port, font, column width, highlight style, buzzer |
| `satellites` | Which satellites to track, by NORAD catalog number |

**Before running for real:**

1. Set `location.grid_square` in `config.yaml` — the script refuses to run
   with the placeholder `SET_ME` left in place.
2. Review the `satellites` list. It's seeded from amsat.org/status crossed
   with CelesTrak's current amateur TLE set (as of 2026-08-08) — delete
   anything you don't care about, or add more by NORAD ID. A few satellites
   shown active on AMSAT's status page (CAS-3H, IO-86, RS95S, Foresail-1p,
   HC1PX, T.Microsat-1) aren't in CelesTrak's amateur TLE group yet and are
   called out in a comment at the bottom of the file — add a `norad_id` for
   them once you find one.

## Usage

```
pipenv run python print_passes.py --dry-run   # preview in the terminal
pipenv run python print_passes.py             # print for real
```

| Flag | Purpose |
|---|---|
| `--dry-run` | Print the report to stdout instead of the printer |
| `--date YYYY-MM-DD` | Report a specific calendar day (full local 00:00-24:00) instead of the next `hours_ahead` from now |
| `--grid-square GRID` | Override `location.grid_square` for this run only |
| `--config PATH` | Use a config file other than `config.yaml` |
| `-v`, `--verbose` | Debug-level logging |

If the physical receipt doesn't line up cleanly at the configured column
count (font rendering varies slightly by printer firmware), do a real test
print and adjust `printer.columns`, or switch `printer.font` between `"a"`
(larger, 42 cols) and `"b"` (condensed, 56 cols).

### Rover trips

`--date` and `--grid-square` combine to let you prep one slip per stop before
you ever leave the house:

```
pipenv run python print_passes.py --date 2026-08-15 --grid-square DM04
pipenv run python print_passes.py --date 2026-08-16 --grid-square DM12jr
```

Each slip's header shows its grid square so the stack doesn't get mixed up.

## Automation (cron)

```
0 6 * * * cd /path/to/passes && /usr/bin/pipenv run python print_passes.py >> cron.log 2>&1
```

- `crontab -e` runs with a minimal environment — the `cd` and full path to
  `pipenv` matter; run `which pipenv` if `/usr/bin/pipenv` isn't right for
  your system.
- The default window (`pass_prediction.hours_ahead`) is relative to whenever
  the job actually runs, not midnight — a 6 AM run covers the next
  `hours_ahead` hours from 6 AM. Tune it to taste.
- Report timestamps use the system's local timezone, so make sure the
  machine running cron has the right one set.
- `tle_cache.txt` refreshes automatically once older than
  `tle.max_cache_age_hours`; a failed fetch falls back to the stale cache
  rather than crashing the job.

## Project structure

```
passes/
├── config.yaml       # your location, satellite list, and printer settings
├── print_passes.py   # entry point — run this from cron
├── lib/
│   ├── grid.py       # Maidenhead grid square -> lat/lon
│   ├── tle.py        # CelesTrak TLE fetch/cache + NORAD-ID matching
│   ├── passes.py     # Skyfield-based AOS/max-elevation/LOS computation
│   └── printer.py    # report formatting + ESC/POS printer output
└── tle_cache.txt     # auto-generated TLE cache (safe to delete)
```

## Acknowledgments

- [AMSAT](https://www.amsat.org/) for the satellite status and frequency data.
- [CelesTrak](https://celestrak.org/) for TLE data.
- [Skyfield](https://rhodesmill.org/skyfield/) for orbital mechanics.
- [python-escpos](https://github.com/python-escpos/python-escpos) for
  ESC/POS printer support.

## License

BSD 3-Clause — see [`LICENSE`](LICENSE).

## Contributing

This is entirely vibe-coded and likely has some bugs! Feel free to point your clanker at it and submit a PR.
