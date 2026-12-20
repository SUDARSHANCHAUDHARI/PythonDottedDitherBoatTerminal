# PythonDottedDitherBoatTerminal

**Web version:** https://ditherboat-three.sudarshantechlabs.com

![License: MIT](https://img.shields.io/badge/license-MIT-green) ![Python 3](https://img.shields.io/badge/python-3-blue) ![Terminal](https://img.shields.io/badge/platform-terminal-black)

> A rowboat with a gull on rippling water, dithered into dot glyphs in 24-bit colour, from green day through gold sunset to navy night, right in your terminal.

## Screenshots

![PythonDottedDitherBoatTerminal screenshot 1](screenshots/screenshot-1.jpg)
![PythonDottedDitherBoatTerminal screenshot 2](screenshots/screenshot-2.jpg)
![PythonDottedDitherBoatTerminal screenshot 3](screenshots/screenshot-3.jpg)
![PythonDottedDitherBoatTerminal screenshot 4](screenshots/screenshot-4.jpg)

## Overview

PythonDottedDitherBoatTerminal is the terminal edition of the ThreeJSDottedDitherBoat three.js piece. A small rowboat sits on calm water with a gull on its stern, and rings spread out from the hull. Every cell is dithered between a few palette tones with the glyphs ` · • ●` and full blocks, using an 8x8 ordered (Bayer) threshold anchored to surface coordinates: the water's pattern stays on the water and the boat's pattern travels with the boat. It is one Python file with no dependencies.

## Features

- An 8 × 8 ordered (Bayer) dither anchored to surface coordinates, so the water keeps its pattern and the boat's pattern travels with the boat.
- Each cell is sampled 2 × 4 (`SUB_X, SUB_Y = 2, 4`), which makes the samples square given 1:2 terminal cells, then stepped between palette tones with the glyph ramp ` · • ●` plus a full cell.
- Three palettes — day, sunset and night — holding the same values as the three.js twin, with the camera pulling back as it gets darker.
- A 0.9-second dithered dissolve when you switch palette, rather than a hard cut.
- A rowboat that bobs on the swell with a gull on its stern, and rings spreading from the hull.
- A slider on the left edge showing where the time of day sits, moon at the top and sun at the bottom.
- A snapshot mode (`--at`) that needs no interactive terminal, so it works in pipes and scripts, plus an off-screen benchmark mode.

## Usage

```sh
git clone https://github.com/SUDARSHANCHAUDHARI/PythonDottedDitherBoatTerminal.git
cd PythonDottedDitherBoatTerminal
```

```sh
python3 dither_boat.py                                   # live, fills the terminal
python3 dither_boat.py --at 12                           # print one frame at t = 12 s and exit
python3 dither_boat.py --at 12 --palette night --size 120x40
python3 dither_boat.py --bench 5 --size 120x40           # time frames (output discarded)
```

## Keys

- `P` next palette (day, sunset, night), with a dithered dissolve between them
- `Space` pause
- `R` restart the clock
- `Q` or `Ctrl-C` quit

A slider on the left edge shows where the time of day sits, moon at the top and sun at the bottom.

## Options

- `--at T` prints one frame at time `T` seconds and exits. It needs no interactive terminal, so it works in pipes and scripts.
- `--palette NAME` starts on `day`, `sunset` or `night` (default `day`).
- `--size WxH` renders `W` columns by `H` rows (minimum 20x10) instead of the terminal size.
- `--bench SECONDS` renders frames for that long, discards them and prints the frame rate.

## Requirements

- Python 3, standard library only. No `pip install`.
- A terminal with 24-bit (truecolor) ANSI colour and a font with the `·`, `•` and `●` glyphs.
- Live mode reads keys through `termios`, so it needs macOS or Linux. `--at` and `--bench` do not use it.

## How It Works

- **Raster.** Each terminal cell is 2x4 samples, so samples are square on a 1:2 cell. The boat is rasterised into those samples and its bobbing is pre-computed in 12 phases.
- **Dithering.** Every cell's tone is quantised to 4 levels with the 8x8 Bayer matrix. The water reads the matrix by its own world coordinates and the boat by its own frame, so neither pattern swims on the screen. The fraction between two levels picks a glyph that lights about that much of the cell.
- **Palettes.** Day, sunset and night use the same values as the web version, with the camera moving back as it gets darker. Switching palettes dissolves cell by cell over 0.9 seconds in a fixed random order.

## Tech Stack

- **Language**: Python 3, standard library only — no `pip install`, no `requirements.txt`
- **Rendering**: 24-bit ANSI escape codes, 2 × 4 raster samples per cell, glyph ramp ` · • ●` plus full cells
- **Dithering**: an 8 × 8 Bayer matrix (ranks 0–63) indexed by surface coordinates, never by screen cell
- **Input**: `termios` and `tty` for cbreak-mode keys
- **Build**: none

## License

MIT © 2026 Sudarshan Kishor Chaudhari (SudarshanTechLabs) — see [LICENSE](LICENSE).

---

## About

I'm Sudarshan Kishor Chaudhari, a Senior Quality Engineer, Test Automation specialist, and AI systems builder based in Bangkok, Thailand.

I have 13+ years of experience in software quality engineering, working across SaaS, fintech, gaming, web, mobile, cloud, and digital signage platforms. My background combines hands-on test automation with QA leadership, test strategy, CI/CD, release quality, production investigation, and cross-platform validation.

Alongside my professional QA career, I run [SudarshanTechLabs](https://sudarshantechlabs.com/), my independent engineering and product lab where I design, build, test, and ship software across Android, web, AI, cybersecurity, developer tooling, and cross-platform applications.

### What I work on

- ⚙️ **Quality Engineering & Test Automation** — Playwright, Selenium, Cypress, Appium, API testing, automation frameworks, end-to-end testing, CI/CD, release gates, GitHub Actions, risk-based testing, and production validation
- 🤖 **AI Systems & Automation** — AI agents, multi-agent orchestration, MCP servers, AI-assisted QA, prompt tooling, developer workflows, automation systems, and Claude Code plugins
- 📱 **Mobile & Cross-Platform Applications** — Android applications built with Kotlin and Jetpack Compose, Google Play releases, automated build and publishing pipelines, and cross-platform development spanning iOS, web, Windows, and macOS
- 🌐 **Web Applications & Platforms** — Full-stack applications using Next.js, TypeScript, Firebase, Cloudflare, REST APIs, and modern web infrastructure
- 🛠️ **Developer Tooling & CLI Engineering** — Rust, Python, TypeScript, CLI utilities, multi-repository tooling, build automation, release tooling, and engineering productivity systems
- 🛡️ **Cybersecurity & Observability** — Threat detection, log analysis, security auditing, vulnerability assessment, monitoring, and security-focused developer tools
- 📺 **Digital Signage & Device Platforms** — Content validation, playback testing, device compatibility, production investigation, monitoring, and QA across diverse hardware and operating-system environments

My work sits at the intersection of quality engineering, automation, AI, and software development. I approach products with a QA mindset from the beginning: understanding failure modes, designing for testability, automating repetitive work, and building release confidence into the engineering process.

Through SudarshanTechLabs, I also build products and tools from idea to production, covering architecture, development, testing, CI/CD, release automation, monitoring, and ongoing maintenance.

🌐 [sudarshantechlabs.com](https://sudarshantechlabs.com/) · 💼 [LinkedIn](https://linkedin.com/in/sudarshan-chaudhari) · 🐙 [GitHub](https://github.com/SUDARSHANCHAUDHARI) · ✉️ [sunny.sudarshan@gmail.com](mailto:sunny.sudarshan@gmail.com)
