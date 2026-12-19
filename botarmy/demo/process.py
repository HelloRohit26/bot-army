"""Start / stop the demo site as its own process, so the frontend can offer it with one click.

A separate process matters: if the demo shared the API's process, a load test against it
would measure Bot Army itself instead of the demo server.
"""

import socket
import subprocess
import sys
import time
import urllib.request

from botarmy import config


def _is_demo(port: int) -> bool:
    try:
        with urllib.request.urlopen(f"http://127.0.0.1:{port}/api/health", timeout=1) as r:
            return r.status == 200 and b'"ok": true' in r.read() and r.headers.get("X-Demo") == "insightbot"
    except OSError:
        return False


def _port_free(port: int) -> bool:
    with socket.socket() as s:
        return s.connect_ex(("127.0.0.1", port)) != 0


class DemoProcess:
    PORTS = range(8000, 8010)

    def __init__(self):
        self.proc: subprocess.Popen | None = None
        self.port: int | None = None

    def status(self) -> dict:
        if self.port and not _is_demo(self.port):
            self.port = None
        if not self.port and _is_demo(8000):  # started by hand: python -m botarmy demo
            self.port = 8000
        return {"running": self.port is not None, "url": f"http://localhost:{self.port}" if self.port else None}

    def start(self) -> dict:
        if self.status()["running"]:
            return self.status()
        port = next((p for p in self.PORTS if _port_free(p)), None)
        if port is None:
            raise RuntimeError("Ports 8000-8009 are all in use.")
        self.proc = subprocess.Popen([sys.executable, "-m", "botarmy", "demo", "--port", str(port), "--with-parent"],
                                     cwd=str(config.ROOT), stdin=subprocess.PIPE, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
        for _ in range(60):
            if _is_demo(port):
                self.port = port
                return self.status()
            time.sleep(0.1)
        self.stop()
        raise RuntimeError("The demo site did not start.")

    def stop(self) -> dict:
        if self.proc:
            self.proc.terminate()
            self.proc.stdin.close()
            self.proc.wait(timeout=5)
            self.proc = None
            self.port = None
        return self.status()
