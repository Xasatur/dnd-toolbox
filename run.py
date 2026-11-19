"""Start the local API and Streamlit UI together on Windows, macOS, or Linux."""

from __future__ import annotations

import os
import signal
import subprocess
import sys
import time

from dotenv import load_dotenv

load_dotenv()
python = sys.executable
api_host = os.getenv("TOOLBOX_API_HOST", "127.0.0.1")
api_port = os.getenv("TOOLBOX_API_PORT", "8000")
ui_port = os.getenv("TOOLBOX_UI_PORT", "8501")
os.environ.setdefault("TOOLBOX_API_URL", f"http://127.0.0.1:{api_port}")
processes = [
    subprocess.Popen(
        [
            python,
            "-m",
            "uvicorn",
            "src.api.app:app",
            "--host",
            api_host,
            "--port",
            api_port,
        ]
    ),
    subprocess.Popen(
        [python, "-m", "streamlit", "run", "src/ui/ui.py", "--server.port", ui_port]
    ),
]

try:
    while all(process.poll() is None for process in processes):
        time.sleep(0.25)
except KeyboardInterrupt:
    pass
finally:
    for process in processes:
        if process.poll() is None:
            process.send_signal(signal.SIGTERM)
    for process in processes:
        try:
            process.wait(timeout=5)
        except subprocess.TimeoutExpired:
            process.kill()
