# PythonDottedDitherBoatTerminal Repository Instructions

## Scope

PythonDottedDitherBoatTerminal is a single Python file, `dither_boat.py`, that draws the dithered rowboat in a terminal with 24-bit ANSI colour. It uses the Python 3 standard library only, with no build step. Do not add third-party packages, a packaging setup, a backend or analytics unless the project owner explicitly asks.

## Behavior contracts

- Standard library only: `python3 dither_boat.py` must run on a fresh Python 3 with nothing installed.
- The dither is the 8x8 Bayer matrix (`bayer8()`, ranks 0..63), anchored to surface coordinates: the water's pattern is fixed to the water and the boat's pattern travels with the boat. Never index it by screen cell alone.
- Each cell is 2x4 raster samples, and the glyph ramp ` · • ●` plus a full cell steps between 4 palette tones.
- `PALETTES` holds the same values as the three.js version in `ThreeJS/ThreeJSDottedDitherBoat`; keep the two in step. Day, sunset and night, with the camera moving back as it gets darker.
- Keys: `P` next palette with a 0.9-second dither dissolve, `Space` pause, `R` restart, `Q` or `Ctrl-C` quit.
- `--at T` prints exactly one frame at time `T` and exits with status 0, without touching terminal modes, so it works in pipes. `--palette`, `--size` and `--bench` keep their current meaning.
- Live mode refuses to start without a terminal (exit 2, pointing to `--at`), and always restores the terminal on exit: normal screen, visible cursor, original `termios` settings.
- Keep the current look. Change it only when asked, one part at a time.

## Verification

Compile-check the file, then render one snapshot of each palette; each command must exit 0:

```sh
python3 -m py_compile dither_boat.py
python3 dither_boat.py --at 12 --size 80x24 > /dev/null
python3 dither_boat.py --at 12 --palette sunset --size 80x24 > /dev/null
python3 dither_boat.py --at 12 --palette night --size 80x24 > /dev/null
```

`py_compile` writes `__pycache__/`, which Git ignores. A snapshot shows the colours only in a truecolor terminal, so look at one there (`python3 dither_boat.py --at 12`) after a visual change and ask the owner to confirm it. Live mode needs a real terminal; ask the owner to try the keys.

## Repository safety

- Use `SUDARSHANCHAUDHARI <sunny.sudarshan@gmail.com>` for Git operations.
- Stage files explicitly; do not use `git add .`.
- Never commit `.env*`, credentials, private keys, host-local state, or generated caches.
- This repository is **public**: the project owner approved public visibility on 2026-12-04. Everything committed here is world-readable, so never add anything that should not be.
- Do not add GitHub Actions workflows.
