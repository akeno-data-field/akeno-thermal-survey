# Akeno Thermal Survey

Browser-based surface temperature mapping and survey tool for MLX90640 infrared sensor arrays.

[日本語 README](README.ja.md) · [Akeno Data Field](https://akeno-data-field.kenkoichiban.jp/) · [AFP Lab](https://github.com/akeno-data-field/afp-lab)

## Screenshots

Screenshots of the Japanese interface in v0.2.0 demo mode. All temperatures and survey entries are synthetic examples. Select an image to view it at full size.

| Live temperature map & capture | Survey sessions & measurement presets | Capture history & export |
| :---: | :---: | :---: |
| <a href="docs/screenshots/capture.png"><img src="docs/screenshots/capture.png" alt="Live temperature map & capture" width="240"></a> | <a href="docs/screenshots/presets.png"><img src="docs/screenshots/presets.png" alt="Survey sessions & measurement presets" width="240"></a> | <a href="docs/screenshots/history.png"><img src="docs/screenshots/history.png" alt="Capture history & export" width="240"></a> |

## Purpose

A low-cost measurement instrument for repeatable surveys of surface temperature distributions, rather than a high-resolution thermographic photography system. The MLX90640 measures 32 × 24 pixels (768 values). Large, nearby surfaces such as floors, walls, concrete foundations and equipment are particularly suitable. It does not measure air temperature, heat flux, or distance. Small details become harder to resolve as distance increases. Reflectivity, emissivity, viewing angle and sensor/environment temperature affect readings; no calibration accuracy is claimed. The application uses the driver's nominal emissivity (0.95) and retains invalid pixels.

The local web server provides live thermal maps, repeatable location presets, survey sessions, timed capture, immutable capture records, history, JSON/PNG exports, CSV conversion, and offline clock synchronization. It also supports optional device-specific power monitoring, NetworkManager Wi-Fi switching and systemd shutdown. No cloud service or dedicated phone app is needed.

## Try the demo (no sensor or packages)

```sh
python3 app.py --demo
```

Open http://127.0.0.1:8080/ in a browser. Create a session, select a measurement point, capture, and export. Synthetic data is isolated from hardware data. The interface is currently Japanese; translation is a future task. Python 3.13.5 on Linux x86_64 was used for the release's regression tests.

## Hardware and platform scope

| Configuration | Status |
|---|---|
| MLX90640, Pimoroni PIM366 (110° × 75°), Raspberry Pi 3 Model B+, Breakout Garden | Reference hardware; v0.2.0 installation, regression suite, physical sensor probe and manual web operation verified |
| PIM365 (55° × 35°), Adafruit and other compatible MLX90640 I2C breakouts | Candidate, not physically tested |
| Other Pi models and Blinka-supported Linux SBCs | Candidate; need a suitable I2C setup, runtime profile and hardware verification |
| Linux x86_64 (demo / core tests) | Tested for v0.2.0; no physical sensor test |
| macOS, Windows | Demo/core portability candidates, not validated |
| ESP32, Pico and other microcontrollers | TODO; not supported by this CPython server |

See [hardware and setup](docs/HARDWARE.md) and [runtime and validation](docs/RUNTIME.md).

## Hardware quick start (reference profile)

On the reference Linux platform, enable I2C, verify `0x33`, and set the actual bus clock using the operating system. Use 400 kHz and sensor refresh 1 Hz initially. Stop any other process accessing the sensor before the probe.

```sh
cp config/sensor.pim366.json sensor.json
python3 scripts/setup_runtime.py
.venv/bin/python scripts/probe_sensor.py --frames 10
.venv/bin/python app.py --host 0.0.0.0 --require-auth
```

Use `.venv/bin/python app.py --show-login` to obtain credentials locally, and open `http://<device-ip>:8080/` on a trusted local network. The generated credentials are not for public HTTP use. Authentication is optional in the app; `--host` defaults to localhost. Never expose the built-in HTTP server to the Internet. For a controlled, isolated experiment, LAN use without `--require-auth` is possible, but anyone on the network can access and change data and use any enabled device controls.

`setup_runtime.py` creates a fresh isolated runtime with pinned dependencies and a hashed wheelhouse; it does not upgrade an existing runtime or alter a system service. On a new device, optional Linux service and Wi-Fi configuration are documented separately. Use `sensor.json` or `--sensor-config PATH` to identify another breakout and nominal field of view; unknown fields remain null, never inferred as PIM366. The MLX90640 driver is shared.

## Data and quality

- Capture records preserve all 768 temperature values, validity mask, the selected preset/session snapshots, time, manual distance, display orientation, sensor metadata, and runtime ID. JSON is the primary analysis data; PNG is a visual representation. Existing v0.1.2 datasets retain their schema.
- After sensor initialization or recovery, discard the first completed frame and require two sufficiently complete frames with mean difference at most 5°C before live capture. These are startup heuristics, not an absolute accuracy guarantee.
- Export ZIP from History. Convert offline with `python3 scripts/export_csv.py <export.zip> <output-directory>`.
- Keep the device stationary during startup and use consistent distance, direction, materials and emissivity when comparing surveys. Browser time is user-provided and not independently verified.

## Development and scope

```sh
python3 -m unittest discover -s tests -v
```

v0.2.0 is a publication-oriented generalization of v0.1.2, not a feature release. Existing capture, storage, web interaction and quality rules remain. The Linux device controls are optional; no new sensor type or MCU port is included. See [validation](VALIDATION.md) and [changelog](CHANGELOG.md).

Never commit real captures, device credentials, network profiles, wheelhouse or local virtual environments. Source code is licensed under MIT; third-party libraries remain under their own licenses. See [LICENSE](LICENSE).
