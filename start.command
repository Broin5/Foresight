#!/bin/sh
# Foresight: start on macOS or Linux. The first run installs everything into .venv.
cd "$(dirname "$0")" || exit 1
if [ ! -x .venv/bin/python ]; then
  echo "First start: setting up. This takes a few minutes."
  python3 -m venv .venv || { echo "Python 3 is needed: https://www.python.org/downloads/"; exit 1; }
fi
.venv/bin/python -m pip install -q --disable-pip-version-check -r requirements.txt || exit 1
echo "Starting Foresight. It opens in your browser. Press Ctrl+C to stop it."
.venv/bin/python -m streamlit run app.py --server.address localhost --server.showEmailPrompt false --browser.gatherUsageStats false
