"""ESP Flasher - Webserver für die Home-Assistant-Ingress-Oberfläche."""
import os
from pathlib import Path

from flask import Flask, jsonify, request, send_from_directory
from werkzeug.utils import secure_filename

import flasher
from flasher import ALLOWED_BAUD, FlasherError, Job, JobManager

DATA_DIR = Path(os.environ.get("DATA_DIR", "/data"))
FW_DIR = DATA_DIR / "firmware"
FW_DIR.mkdir(parents=True, exist_ok=True)
STATIC_DIR = Path(__file__).parent / "static"
MAX_UPLOAD_BYTES = 32 * 1024 * 1024
MAX_OFFSET = 0x1000000  # 16 MB Flash-Adressraum

app = Flask(__name__, static_folder=None)
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_BYTES
manager = JobManager()


def error(message, code=400):
    return jsonify(error=message), code


def parse_offset(value):
    offset = int(str(value).strip(), 0)
    if not 0 <= offset < MAX_OFFSET:
        raise ValueError("Offset außerhalb des Flash-Bereichs")
    return offset


def firmware_path(name):
    """Gibt einen sicheren Pfad innerhalb FW_DIR zurück oder None."""
    safe = secure_filename(name or "")
    if not safe or not safe.lower().endswith(".bin"):
        return None
    path = FW_DIR / safe
    return path if path.is_file() else None


@app.get("/")
def index():
    return send_from_directory(STATIC_DIR, "index.html")


@app.get("/api/ports")
def ports():
    try:
        return jsonify(flasher.list_serial_ports())
    except Exception as exc:  # noqa: BLE001
        return error(f"Ports konnten nicht gelesen werden: {exc}", 500)


@app.post("/api/detect")
def detect():
    body = request.get_json(silent=True) or {}
    try:
        baud = int(body.get("baud", 115200))
    except (TypeError, ValueError):
        return error("Ungültige Baudrate")
    try:
        manager.acquire()
    except FlasherError as exc:
        return error(str(exc), 409)
    try:
        chip = flasher.detect_chip(body.get("port", ""), baud)
    except FlasherError as exc:
        return error(str(exc))
    finally:
        manager.release()
    return jsonify(chip=chip)


@app.get("/api/firmware")
def list_firmware():
    items = []
    for p in sorted(FW_DIR.glob("*.bin")):
        st = p.stat()
        items.append({"name": p.name, "size": st.st_size, "mtime": int(st.st_mtime)})
    return jsonify(items)


@app.post("/api/firmware")
def upload_firmware():
    saved = []
    for f in request.files.getlist("file"):
        name = secure_filename(f.filename or "")
        if not name or not name.lower().endswith(".bin"):
            return error(f"'{f.filename}': nur .bin-Dateien sind erlaubt")
        dest = FW_DIR / name
        tmp = FW_DIR / (name + ".part")
        f.save(tmp)
        tmp.replace(dest)  # atomar ersetzen, damit kein halbes Image liegt
        saved.append(name)
    if not saved:
        return error("Keine Datei übermittelt")
    return jsonify(saved=saved), 201


@app.delete("/api/firmware/<path:name>")
def delete_firmware(name):
    path = firmware_path(name)
    if path is None:
        return error("Datei nicht gefunden", 404)
    path.unlink()
    return jsonify(deleted=path.name)


@app.post("/api/flash")
def flash():
    body = request.get_json(silent=True) or {}
    port = body.get("port", "")
    try:
        baud = int(body.get("baud", 460800))
    except (TypeError, ValueError):
        return error("Ungültige Baudrate")
    if baud not in ALLOWED_BAUD:
        return error("Ungültige Baudrate")

    items = body.get("files") or []
    if not items:
        return error("Keine Firmware-Dateien ausgewählt")

    files = []
    for item in items:
        path = firmware_path(str(item.get("name", "")))
        if path is None:
            return error(f"Datei '{item.get('name')}' nicht gefunden")
        try:
            offset = parse_offset(item.get("offset"))
        except (TypeError, ValueError):
            return error(f"Ungültiger Offset für '{path.name}'")
        files.append({"name": path.name, "path": str(path), "offset": offset})

    try:
        flasher.check_port(port)
        job = Job(port, baud, bool(body.get("erase")), files)
        manager.submit(job)
    except FlasherError as exc:
        return error(str(exc), 409 if "bereits" in str(exc) else 400)
    return jsonify(job.to_dict()), 202


@app.get("/api/jobs/<job_id>")
def job_status(job_id):
    job = manager.get(job_id)
    if job is None:
        return error("Job nicht gefunden", 404)
    return jsonify(job.to_dict())


@app.errorhandler(413)
def too_large(_):
    return error(f"Datei zu groß (max. {MAX_UPLOAD_BYTES // (1024 * 1024)} MB)", 413)


if __name__ == "__main__":
    app.run(host="0.0.0.0", port=8099, threaded=True)
