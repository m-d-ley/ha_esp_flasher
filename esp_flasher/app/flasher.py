"""Serielle Ports auflisten, Chip erkennen und Flash-Jobs mit esptool ausfuehren."""
import re
import subprocess
import sys
import threading
import time
import uuid
from collections import OrderedDict

from serial.tools import list_ports

PROGRESS_RE = re.compile(r"\((\d{1,3})\s*%\)")
WROTE_RE = re.compile(r"^Wrote \d+ bytes")
CHIP_RE = re.compile(r"(?:Chip type:|Detecting chip type\.\.\.)\s*(.+)")
ALLOWED_BAUD = {115200, 230400, 460800, 921600}
MAX_JOBS_KEPT = 20


class FlasherError(Exception):
    """Fehler, der dem Benutzer im UI angezeigt wird."""


def list_serial_ports():
    result = []
    for p in sorted(list_ports.comports(), key=lambda p: p.device):
        result.append({
            "device": p.device,
            "description": p.description or "",
            "hwid": p.hwid or "",
        })
    return result


def check_port(port):
    if not port or port not in {p["device"] for p in list_serial_ports()}:
        raise FlasherError(f"Port '{port}' nicht gefunden. Gerät angeschlossen und Liste aktualisiert?")


def _esptool(*args):
    return [sys.executable, "-m", "esptool", *args]


def detect_chip(port, baud=115200):
    """Liest den Chip-Typ per esptool aus. Gibt z. B. 'ESP32-S3 (QFN56)' zurück."""
    check_port(port)
    if baud not in ALLOWED_BAUD:
        raise FlasherError("Ungültige Baudrate")
    cmd = _esptool("--port", port, "--baud", str(baud), "--before", "default_reset",
                   "--after", "no_reset", "chip-id")
    try:
        proc = subprocess.run(cmd, capture_output=True, text=True, timeout=60)
    except subprocess.TimeoutExpired:
        raise FlasherError("Zeitüberschreitung bei der Chip-Erkennung")
    output = (proc.stdout or "") + (proc.stderr or "")
    match = CHIP_RE.search(output)
    if proc.returncode != 0 or not match:
        tail = " | ".join(output.strip().splitlines()[-3:])
        raise FlasherError(f"Chip nicht erkannt: {tail}")
    return match.group(1).strip()


class Job:
    def __init__(self, port, baud, erase, files):
        self.id = uuid.uuid4().hex[:12]
        self.port = port
        self.baud = baud
        self.erase = erase
        self.files = files  # Liste aus {"name", "path", "offset"}
        self.state = "queued"  # queued | running | success | error
        self.progress = 0.0
        self.error = None
        self.log = []
        self.created = time.time()
        self._lock = threading.Lock()

    def _append(self, line):
        with self._lock:
            self.log.append(line)
            if len(self.log) > 2000:
                del self.log[:500]

    def command(self):
        cmd = _esptool("--port", self.port, "--baud", str(self.baud),
                       "--before", "default_reset", "--after", "hard_reset",
                       "write_flash")
        if self.erase:
            cmd.append("--erase-all")
        for f in self.files:
            cmd += [hex(f["offset"]), f["path"]]
        return cmd

    def to_dict(self):
        with self._lock:
            return {
                "id": self.id,
                "state": self.state,
                "progress": round(self.progress, 4),
                "error": self.error,
                "log": list(self.log),
            }

    def run(self):
        self.state = "running"
        total = len(self.files)
        done = 0
        self._append(f"Starte esptool für {total} Datei(en) auf {self.port}")
        try:
            proc = subprocess.Popen(self.command(), stdout=subprocess.PIPE,
                                    stderr=subprocess.STDOUT, text=True, bufsize=1)
            for raw in proc.stdout:
                line = raw.strip()
                if not line:
                    continue
                self._append(line)
                if WROTE_RE.match(line):
                    done += 1
                    self.progress = done / total
                m = PROGRESS_RE.search(line)
                if m:
                    pct = min(int(m.group(1)), 100) / 100
                    self.progress = min((done + pct) / total, 0.999)
            rc = proc.wait()
            if rc == 0:
                self.progress = 1.0
                self.state = "success"
            else:
                self.error = f"esptool beendete mit Code {rc}"
                self.state = "error"
        except Exception as exc:  # noqa: BLE001 - Fehler dem UI melden
            self.error = str(exc)
            self.state = "error"
        if self.state == "error":
            self._append("FEHLER: " + (self.error or "unbekannt"))
        else:
            self._append("Fertig. Gerät wurde neu gestartet.")


class JobManager:
    """Serialisiert den Zugriff auf den seriellen Port (immer nur ein Vorgang)."""

    def __init__(self):
        self._jobs = OrderedDict()
        self._busy = threading.Lock()

    def acquire(self):
        if not self._busy.acquire(blocking=False):
            raise FlasherError("Es läuft bereits ein Vorgang. Bitte warten.")

    def release(self):
        self._busy.release()

    def submit(self, job):
        self.acquire()

        def target():
            try:
                job.run()
            finally:
                self.release()

        self._jobs[job.id] = job
        while len(self._jobs) > MAX_JOBS_KEPT:
            self._jobs.popitem(last=False)
        threading.Thread(target=target, daemon=True).start()

    def get(self, job_id):
        return self._jobs.get(job_id)
