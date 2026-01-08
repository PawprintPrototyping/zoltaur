# zoltaur
Fortune teller (FC 2026)

Build prerequisites:

liblgpio-dev
swig

# See https://github.com/jay3332/pilmoji/issues/42#issuecomment-3640503499 for why (lol)
pip install -U git+https://github.com/jay3332/pilmoji

# Start up procedure
1. Plug in printer, audio device, wled controller, and arduino
1. Enter your venv with everything in requirements.txt installed
1. `streamlit run maxdotaur.py`
1. Connect to the URL it spits out and start up the control process
