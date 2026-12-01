# Runtime integrity / 実行環境の再現性

The checked-in `runtime.profile.json` and `requirements.lock.txt` describe the physically exercised v0.1.2 reference runtime, Python 3.13/aarch64 with 17 exact Python packages. v0.2.0 preserves the package versions. The profile, rather than application code, defines the Python major/minor version and architecture to verify. The current setup script targets Linux/Unix-style venv layout; hardware support is not implied by matching the profile alone.

For a different Blinka-supported platform, create a separate checkout, define a platform-specific `runtime.profile.json`, resolve and validate a complete pinned lock for that platform, then build and probe the actual hardware. Do not simply change the architecture string to claim validation. The original reference lock should remain available in Git history. No other platform-specific locks are claimed as validated in v0.2.0.

`python3 scripts/setup_runtime.py` refuses existing runtime targets; it creates an isolated .venv, prepares the wheels from the exact lock, writes their SHA-256 manifest, installs offline from those wheels, checks pip dependencies, runtime package locations/versions and regression tests. No system package install, service change, or I2C test occurs in this step. Build tools, OS, kernel and native libraries are outside the Python lock; complete SD-card reproducibility is not guaranteed. The manifest records the wheels obtained at preparation time, not an independently signed package provenance manifest.

## Existing v0.1.2 users

Keep the working deployment and dataset. Extract/clone v0.2.0 into a *different* directory. If the old release's lock and cached wheel hashes match, use:

```sh
cp config/sensor.pim366.json sensor.json
python3 scripts/setup_runtime.py --offline-from ~/akeno_thermal_phase1/releases/v0.1.2
```

This only builds the new runtime and runs tests. For manual acceptance, stop the existing service, run the new `scripts/probe_sensor.py --frames 10` with the new .venv, then run the new server manually with a **separate test dataset**, e.g. `.venv/bin/python app.py --host 0.0.0.0 --require-auth --data-dir ./data-v020-test`. Do not run two processes accessing the I2C device. Stop the test server and restart the existing service after the test. Existing Wi-Fi helper and sudoers may remain as installed. No automatic migration or existing-service replacement is included in this publication package. For a permanent switch, preserve the current unit/drop-in and previous release; explicitly reuse the previous `--data-dir` and other runtime flags only after acceptance. Back up the dataset first. Do not publish private data or device configuration.

## Validation boundary

Core regression tests use synthetic data and mocked system operations. Hardware acceptance includes sensor probe, startup frame discard, capture/export, repeated Wi-Fi switch and rollback where enabled, safe shutdown and cold boot. A successful probe is not a calibration certificate. No new release is presumed field-stable before actual-device acceptance.
