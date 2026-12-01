# Changelog

## v0.2.0 — initial public release (2026-12-01)

- Reference Pi 3 B+ / PIM366 verification: isolated offline setup, 26 regression tests, 10 accepted physical frames, and manual web operation. See VALIDATION.md for the remaining verification scope.
- Isolate the unknown-sensor configuration test from the deployed sensor.json. Update the AFP Lab link to its new organization.

- Separate MLX90640 sensor identity and FOV metadata into configuration; PIM366/PIM365 examples, unknown default.
- Separate reference Python/architecture constraint into an explicit runtime profile while retaining isolated, pinned dependency verification.
- Remove the generic probe's fixed Linux bus scan; document reference-specific I2C, power, Wi-Fi and service setup separately.
- Generalize default measurement points and device wording. No changes to existing dataset contents, capture schema, frame gate, rendering, analysis logic or Wi-Fi switching algorithm.
- Add fresh-install entry points and documentation. Default hardware refresh is 1 Hz (field-tested setting); local-only bind remains default.
- TODO: additional validated platform locks, MCU port, UI localization. No feature expansion in this release.

## v0.1.2 — field-tested baseline

Isolated runtime, locked dependencies, startup frame exclusion/quality gate, runtime metadata; previous Wi-Fi and shutdown functions retained.
