# infinity — Space Race autonomous pipeline

Team **infinity** (co-44345, home spaceport Plesetsk) in the Durable Intelligence Space Race simulation.
Final result: rank 4 of 128, Net Economic Value about $68.4M.

## What it does

- `m2.py` — the main loop. Builds a rocket and a packed compute satellite at Plesetsk, launches to a
  parking orbit (`sso_polar`), transfers to the Earth-Moon L2 halo (`eml2_halo`) on a low-energy
  trajectory, deploys the satellite, binds its onboard controller and scraps the spent stage.
  Settings live in `m2_cfg.json`.
- `gnc/ascent.py` — ascent guidance (gravity turn, then altitude-hold second stage to ~190 km).
- `gnc/csat8.py` — onboard compute-satellite controller (thermal and power throttling).
- `gnc/hub.py` — minimal controller for transfer stages.
- `sr.py`, `do.py`, `ingest.py`, `stand.py` — small API client, action helper, event-stream ingester, test-stand wrapper.
- `dish.py`, `pad2.py`, `repay.py` — one-off helpers for ground dishes, a second ground station and credit repayment.
- `*.log` — run logs from the match.

## Setup

The API token is read from a `.token` file in this folder. It is not in the repository.

## Offline tests

Run `python3 -B -m unittest discover -s tests -v` from the repository root.
No packages, API credentials or network connection are needed. The flight and
satellite tests supply local versions of the simulator's math helpers. Mission
tests copy the manager to a temporary directory, replace the Space Race client
with a fake and stop at the first sleep. They check outgoing commands and local
state across restarts. They cannot verify server acceptance or orbital physics.

## Continuous integration and delivery

GitHub Actions checks syntax and runs the suite on Python 3.11 and 3.14 on
pushes, pull requests and manual runs. After both versions pass, main and
v-prefixed tag runs outside pull requests provide a downloadable source archive
under Actions → Infinity CI and delivery → Artifacts for 14 days.

The archive contains scripts, tests, README and the checked-in configuration.
It excludes credentials, logs and mission state. It does not deploy or launch
anything. Use a fresh directory for offline testing. Never start the live
manager as a smoke test. Even with stop_tick set to zero, it can still issue
commands for existing hardware.
