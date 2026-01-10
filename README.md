# zoltaur
Fortune teller (FC 2026)

Build prerequisites:

liblgpio-dev
swig

# Start up procedure
Note that the systemd service units included in `systemd` should handle this for you.
1. Plug in printer, audio device, wled controller, and arduino
1. Enter your venv with everything in requirements.txt installed
1. `streamlit run maxdotaur.py`
1. Connect to the URL it spits out and start up the control process

# Installing unit files
`./systemd/install.sh`