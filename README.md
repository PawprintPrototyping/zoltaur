# zoltaur
Fortune teller (FC 2026)

## Prerequisites

System packages (Linux):
- `liblgpio-dev`
- `swig`
- `libusb-1.0-0`
- `alsa-utils` (`aplay`)

## Provisioning with Ansible

`ansible/setup.yml` installs system packages, creates `.venv` with `requirements.txt`, configures udev rules, ALSA, and `python-escpos`, and enables the `control.service` and `zoltaur.service` user units from `ansible/systemd/user/`:

```bash
ansible-playbook -i ansible/inventory.yaml ansible/setup.yml
```

### Managing Services

Both `control.service` (hardware loop) and `zoltaur.service` (Streamlit UI) run as user systemd services:

```bash
systemctl --user restart control.service
systemctl --user restart zoltaur.service
```

To check their status:

```bash
systemctl --user status control.service zoltaur.service
```

## Manual Start Up

1. Plug in the printer, audio device, WLED controller, and Arduino.
2. Activate `.venv` with everything in `requirements.txt` installed (`source .venv/bin/activate`).
3. Start the hardware control loop:
   ```bash
   python3 mindotaur/control.py
   ```
4. Optionally, start the Streamlit management UI:
   ```bash
   streamlit run maxdotaur.py
   ```