"""
Log analyser API

Takes a log file, runs the C parser on it and returns the report as JSON.
Also serves the web page at /, which uses the same API.
"""

import json
import os
import subprocess
import tempfile
from pathlib import Path

from flask import Flask, jsonify, render_template, request
from werkzeug.exceptions import HTTPException

ROOT = Path(__file__).resolve().parent.parent
PARSER = Path(os.environ.get("PARSER_PATH", ROOT / "parser" / "build" / "parser"))
LOGS_DIR = Path(os.environ.get("LOGS_DIR", ROOT / "logs")).resolve()
MAX_UPLOAD_MB = int(os.environ.get("MAX_UPLOAD_MB", "50"))
TIMEOUT_SECONDS = 30

app = Flask(__name__)
app.config["MAX_CONTENT_LENGTH"] = MAX_UPLOAD_MB * 1024 * 1024


class AnalysisError(Exception):
    """The parser could not produce a report."""


def run_parser(path):
    """Run the C parser on one file and return its report as a dictionary."""
    try:
        result = subprocess.run(
            [str(PARSER), "--json", str(path)],
            capture_output=True,
            timeout=TIMEOUT_SECONDS,
        )
    except FileNotFoundError:
        raise AnalysisError("The parser isn't built yet. Run make in the parser folder.")
    except subprocess.TimeoutExpired:
        raise AnalysisError(f"The file took longer than {TIMEOUT_SECONDS} seconds to read.")

    if result.returncode != 0:
        app.logger.error("parser failed: %s", result.stderr.decode(errors="replace"))
        raise AnalysisError("The parser could not read that file.")
    return json.loads(result.stdout)


def find_log(name):
    """
    Turn a file name from a request into a path inside the logs folder.

    Returns None if there's no such file, or if the name points outside the folder
    (such as ../../etc/passwd), so a request can only ever read logs.
    """
    try:
        path = (LOGS_DIR / name).resolve()
        if path.is_relative_to(LOGS_DIR) and path.is_file():
            return path
    except (OSError, ValueError):
        pass
    return None


@app.get("/")
def home():
    return render_template("index.html", max_mb=MAX_UPLOAD_MB)


@app.get("/health")
def health():
    """Says whether the service can do its job, which needs the parser to be built."""
    ready = PARSER.is_file()
    return jsonify(status="ok" if ready else "parser missing"), 200 if ready else 503


@app.get("/logs")
def list_logs():
    names = sorted(p.name for p in LOGS_DIR.glob("*.log") if p.is_file())
    return jsonify(logs=names)


@app.post("/analyze")
def analyze():
    """
    Analyse a log file. Send either:
      - a file upload in a form field called "file", or
      - JSON naming a file in the logs folder: {"log_file": "sample.log"}
    """
    upload = request.files.get("file")
    if upload:
        with tempfile.NamedTemporaryFile(suffix=".log") as saved:
            upload.save(saved)
            saved.flush()
            return jsonify(log_file=upload.filename, **run_parser(saved.name))

    body = request.get_json(silent=True)
    name = body.get("log_file") if isinstance(body, dict) else None
    if not isinstance(name, str) or not name:
        return jsonify(error='Upload a file, or send JSON like {"log_file": "sample.log"}.'), 400

    path = find_log(name)
    if path is None:
        return jsonify(error=f"There's no log called {name}."), 404
    return jsonify(log_file=name, **run_parser(path))


@app.errorhandler(AnalysisError)
def analysis_failed(error):
    return jsonify(error=str(error)), 500


@app.errorhandler(413)
def too_large(_error):
    return jsonify(error=f"That file is over the {MAX_UPLOAD_MB} MB limit."), 413


@app.errorhandler(HTTPException)
def http_error(error):
    return jsonify(error=error.description), error.code


if __name__ == "__main__":
    app.run(host="127.0.0.1", port=5000)
