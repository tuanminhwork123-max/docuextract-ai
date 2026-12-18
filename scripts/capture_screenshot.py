"""Headless Chrome screenshot verification script for DocuExtract AI.

Starts the FastAPI app on 127.0.0.1:8101, waits for ``/api/health``, captures a
1440x920 dashboard screenshot to ``docs/screenshots/dashboard.png``, shuts down
uvicorn cleanly, and asserts the resulting PNG is > 30,000 bytes.
"""

from __future__ import annotations

from pathlib import Path
import subprocess
import sys
import time
import urllib.error
import urllib.request

PROJECT_ROOT = Path(__file__).resolve().parent.parent
CHROME_EXE = Path(r"C:\Program Files\Google\Chrome\Application\chrome.exe")
OUTPUT_PNG = PROJECT_ROOT / "docs" / "screenshots" / "dashboard.png"
HOST = "127.0.0.1"
PORT = 8101
BASE_URL = f"http://{HOST}:{PORT}"


def wait_for_health(timeout_sec: float = 20.0) -> None:
    deadline = time.monotonic() + timeout_sec
    last_error: Exception | None = None
    while time.monotonic() < deadline:
        try:
            with urllib.request.urlopen(f"{BASE_URL}/api/health", timeout=2.0) as resp:
                if resp.status == 200:
                    return
        except (urllib.error.URLError, TimeoutError, ConnectionError) as exc:
            last_error = exc
        time.sleep(0.35)
    raise RuntimeError(f"Server did not become healthy within {timeout_sec}s: {last_error}")


def main() -> None:
    if not CHROME_EXE.exists():
        raise FileNotFoundError(f"Chrome executable not found at {CHROME_EXE}")

    OUTPUT_PNG.parent.mkdir(parents=True, exist_ok=True)
    if OUTPUT_PNG.exists():
        OUTPUT_PNG.unlink()

    server = subprocess.Popen(
        [
            sys.executable,
            "-m",
            "uvicorn",
            "app.main:app",
            "--host",
            HOST,
            "--port",
            str(PORT),
        ],
        cwd=str(PROJECT_ROOT),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )

    try:
        wait_for_health()
        cmd = [
            str(CHROME_EXE),
            "--headless=new",
            "--disable-gpu",
            "--hide-scrollbars",
            "--no-first-run",
            "--no-default-browser-check",
            "--window-size=1440,920",
            "--virtual-time-budget=5000",
            f"--screenshot={OUTPUT_PNG}",
            f"{BASE_URL}/?demo=1",
        ]
        result = subprocess.run(cmd, capture_output=True, text=True, check=False)
        if result.returncode != 0:
            raise RuntimeError(
                f"Chrome screenshot failed (code {result.returncode}): {result.stderr}"
            )
    finally:
        server.terminate()
        try:
            server.wait(timeout=8)
        except subprocess.TimeoutExpired:
            server.kill()
            server.wait(timeout=5)

    if not OUTPUT_PNG.exists():
        raise AssertionError(f"Screenshot was not created at {OUTPUT_PNG}")

    size_bytes = OUTPUT_PNG.stat().st_size
    assert size_bytes > 30_000, f"Screenshot too small ({size_bytes} bytes); possible blank page."
    print(f"Captured {OUTPUT_PNG} ({size_bytes:,} bytes)")


if __name__ == "__main__":
    main()
