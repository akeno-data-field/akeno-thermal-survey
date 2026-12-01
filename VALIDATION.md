# Validation — v0.2.0

- Source baseline: distributed v0.1.2 runtime update payload; its dependency lock was retained unchanged.
- Environment: Linux x86_64, CPython 3.13.5.
- 22 existing tests + 4 new configuration tests: 26/26 passed (`python3 -m unittest discover -s tests -v`).
- Python compile, JavaScript syntax and shell syntax checks passed.
- NetworkManager interactions in tests are mocked. Real Wi-Fi switching and rollback, privileged installation, cold boot and shutdown of v0.2.0 remain unverified. See the physical probe and installation results below.
- The existing v0.1.2 deployment has been used for real surveys with PIM366/Pi 3 B+; this does not establish physical compatibility for any other platform.
- The profile/lock generalization does not generate or validate locks automatically for other platforms.
- No real measurements, passwords, Wi-Fi UUIDs, device credentials or existing local runtime are packaged.

## Candidate revision 2 (before public release)

- Fixed the unknown-sensor configuration test to use temporary fixtures instead of the deployed sensor.json. No runtime or hardware behavior changed.
- Linux x86_64 / CPython 3.13.5: all 26 tests passed with each of the generic, PIM366 and PIM365 configurations (78 test executions total).
- The Pi 3 B+ acceptance log for candidate revision 1 confirmed offline installation of the 17 locked packages, pip check, and runtime verification. The setup then stopped at the configuration-dependent test. The corrected candidate passed the following Raspberry Pi reference checks.

## Reference hardware verification — 2026-12-01

The maintainer reported successful web operation and supplied a terminal log for candidate revision 2 (the code published as v0.2.0).

- Raspberry Pi 3 Model B+, Pimoroni PIM366 (110° × 75°), MLX90640 at I2C address 0x33; Linux aarch64, Debian GNU/Linux 13 (Trixie), CPython 3.13.5.
- Offline setup from the existing v0.1.2 wheelhouse: all 17 locked packages installed; `pip check` reported no broken requirements; `system_site_packages` was false.
- All 26 regression tests passed on the Pi.
- Physical probe at 1 Hz refresh and requested 400 kHz I2C: first frame discarded, second used for warm-up, 10 subsequent frames accepted; 767 of 768 pixels valid in each accepted frame. Acquisition took approximately 2.03 seconds per accepted frame. Blinka reported that the actual Linux I2C frequency is controlled by the OS, not Python.
- Manual hardware-mode web server started with a separate test data directory; the maintainer confirmed operation. The log does not establish separate acceptance of every capture/export or device-control function.
- The existing v0.1.2 systemd service was restarted successfully after the test.

The v0.2.0 release code and locked packages are unchanged from candidate revision 2. Documentation was updated to reflect these results. Optional systemd installation, Wi-Fi switching/rollback, shutdown, cold boot, and additional hardware/platform configurations remain to be verified for v0.2.0. The test is not a measurement accuracy calibration.
