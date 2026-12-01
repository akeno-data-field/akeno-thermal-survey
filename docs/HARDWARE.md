# Hardware and device setup / ハードウェア設定

## Sensor

MLX90640, I2C (normally `0x33`), using Adafruit Blinka's `board.SCL`, `board.SDA` and the Adafruit MLX90640 Python driver. Use voltage levels and pull-ups appropriate to the breakout and host; do not assume all breakout boards accept 5 V. Disconnect power before wiring. Pimoroni Breakout Garden is convenient but not required.

`config/sensor.pim366.json`: wide 110° × 75°; `config/sensor.pim365.json`: 55° × 35°. Copy the appropriate example to `sensor.json`, or pass `--sensor-config` to both probe and app. For another breakout, set vendor, model, nominal FOV and actual I2C address. Unknown vendor/model/FOV are null. FOV describes metadata only, not optical calibration. No other sensor models are supported in this release.

### Raspberry Pi reference

Raspberry Pi OS/Debian Trixie aarch64, Python 3.13.5, Raspberry Pi 3 B+, PIM366, Breakout Garden. Install the distribution's Python venv support and i2c-tools if not already present. Some wheel builds may also need the compiler and Python headers. Enable I2C with `raspi-config` or the appropriate boot configuration. In `/boot/firmware/config.txt` on Trixie, ensure a single effective configuration:

```ini
dtparam=i2c_arm=on
dtparam=i2c_arm_baudrate=400000
```

Reboot, check access to `/dev/i2c-1` for the normal service user and `i2cdetect -y 1` (stop the sensor service first). Expect `33` for a default-address sensor. Blinka may warn that setting frequency in Python is ignored on Linux; change the actual bus speed via the OS. Use 1 Hz sensor refresh as the initial setting. No software changes can fix incorrect physical contacts; confirm that the HAT seats fully and does not touch the CPU cooler.

Power: choose the manufacturer's recommended supply (Pi 3 B+ nominally 5 V/2.5 A). Field operation with a USB mobile battery was observed to work despite a low-voltage warning; this is not a guarantee for other batteries or cables. Low voltage remains a diagnostic warning, not a capture gate; investigate active or repeated undervoltage because it can cause unreliable operation or data loss. Battery state of charge is not measured. Use `vcgencmd get_throttled` where available.

## Optional Linux device controls

These are existing reference-environment tools, not prerequisites for thermal measurements. The app probes power/health facilities opportunistically; unavailable metrics are null. Wi-Fi control is available only if the separately installed root-owned helper is present and functional. It currently targets NetworkManager's `wlan0` on Linux and expects systemd/DBus, two tested connection profiles, AP shared IPv4 and a fixed AP address. No MCU or alternative OS adapter is provided.

For a fresh systemd installation (does not replace existing service or overrides), after the probe succeeds:

```sh
bash scripts/install-service.sh
```

It binds to the local network with application authentication by default. For an isolated trusted LAN only, `--trusted-lan` explicitly disables the login. If a service already exists, do not reinstall or overwrite it. Use a separate validated deployment and preserve the previous unit, drop-ins and data path.

For optional Wi-Fi switching, first create and verify an infrastructure and WPA2 access-point connection using the OS. Use local console or wired Ethernet when experimenting. `nmcli -f NAME,UUID,TYPE,DEVICE connection show` lists profiles. Then, as the normal service user:

```sh
python3 scripts/install_wifi.py --home '<home profile UUID>' --ap '<AP profile UUID>'
```

The installer preserves existing NetworkManager profiles and refuses to replace existing helper files. It installs only a fixed command allowlist; no network switch is performed. Open APs are rejected by default; `--allow-open-ap` exists only for controlled private experiments, not public use. A working AP and reliable checkpoint rollback must be verified on the actual device. After switching, reconnect the browser and confirm within 180 seconds. An expired or failed switch requests rollback; not a guarantee against all network/OS failures.

For optional systemd shutdown, grant the normal service user only the exact command `/usr/bin/systemctl poweroff` via a validated sudoers rule, using `sudo visudo -f /etc/sudoers.d/akeno-thermal-poweroff`. Example (replace `surveyuser`):

```sudoers
surveyuser ALL=(root) NOPASSWD: /usr/bin/systemctl poweroff
```

Start the app with `--allow-shutdown` or include it when installing a new service. Do not enable privileged controls on an untrusted or public network. Verify the device is fully halted before disconnecting power; a lost browser connection is not evidence of shutdown completion.

## References

- https://shop.pimoroni.com/products/mlx90640-thermal-camera-breakout
- https://docs.circuitpython.org/projects/mlx90640/en/latest/
- https://github.com/adafruit/Adafruit_Blinka
- https://www.raspberrypi.com/documentation/computers/raspberry-pi.html
