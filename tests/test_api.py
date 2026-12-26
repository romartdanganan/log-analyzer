"""Tests for the web API, using the real parser behind it."""

import io

import main
import pytest


@pytest.fixture
def client(tmp_path, monkeypatch):
    logs = tmp_path / "logs"
    logs.mkdir()
    (logs / "app.log").write_text("2024-01-21 10:00:01 ERROR Disk full\n")
    (tmp_path / "secret.txt").write_text("ERROR do not show this\n")
    (logs / "sneaky.log").symlink_to(tmp_path / "secret.txt")
    monkeypatch.setattr(main, "LOGS_DIR", logs.resolve())
    return main.app.test_client()


def test_analyzes_a_log_in_the_folder(client):
    response = client.post("/analyze", json={"log_file": "app.log"})
    assert response.status_code == 200
    assert response.json["log_file"] == "app.log"
    assert response.json["error_count"] == 1


def test_analyzes_an_upload(client):
    upload = (io.BytesIO(b"2024-01-21 10:00:01 FATAL Gone\n"), "mine.log")
    response = client.post("/analyze", data={"file": upload})
    assert response.status_code == 200
    assert response.json["levels"]["fatal"] == 1
    assert response.json["log_file"] == "mine.log"


@pytest.mark.parametrize("name", ["../secret.txt", "/etc/passwd", "sneaky.log", ".", "nope.log", "a\0b", "x" * 5000])
def test_only_reads_files_in_the_logs_folder(client, name):
    response = client.post("/analyze", json={"log_file": name})
    assert response.status_code == 404
    assert "do not show" not in response.text


@pytest.mark.parametrize("request_body", [
    {}, {"json": {}}, {"json": ["app.log"]}, {"json": {"log_file": 5}},
    {"data": "{broken", "content_type": "application/json"},
])
def test_explains_a_bad_request(client, request_body):
    response = client.post("/analyze", **request_body)
    assert response.status_code == 400
    assert "Upload a file" in response.json["error"]


def test_refuses_a_file_that_is_too_big(client, monkeypatch):
    monkeypatch.setitem(main.app.config, "MAX_CONTENT_LENGTH", 1000)
    response = client.post("/analyze", data={"file": (io.BytesIO(b"x" * 2000), "big.log")})
    assert response.status_code == 413
    assert "MB limit" in response.json["error"]


def test_health_reports_a_missing_parser(client, monkeypatch, tmp_path):
    assert client.get("/health").status_code == 200
    monkeypatch.setattr(main, "PARSER", tmp_path / "missing")
    assert client.get("/health").status_code == 503
    response = client.post("/analyze", json={"log_file": "app.log"})
    assert response.status_code == 500
    assert "make" in response.json["error"]


def test_page_and_list_of_logs(client):
    assert "Choose a log file" in client.get("/").text
    assert "app.log" in client.get("/logs").json["logs"]
