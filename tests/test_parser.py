"""Tests for the C parser, run on the real program."""

import random
import subprocess

import pytest
from conftest import PARSER


def level_of(report):
    return next(level for level, count in report["levels"].items() if count)


@pytest.mark.parametrize("line, level", [
    ("2024-01-21 10:00:01 ERROR Disk full", "error"),
    ("2024-01-21 10:00:01 error Disk full", "error"),
    ("2024-01-21T10:00:01Z [error] Disk full", "error"),
    ("[2024-01-21 10:00:01] ERROR: Disk full", "error"),
    ("Jan 21 10:00:01 web1 sshd[311]: error: Disk full", "error"),
    ("2024-01-21 10:00:01 CRITICAL Disk full", "fatal"),
    ("2024-01-21 10:00:01 WARNING Disk nearly full", "warn"),
    ("ts=2024-01-21T10:00:01Z level=error msg=full", "error"),
    ('{"time":"2024-01-21T10:00:01Z","level":"error","msg":"full"}', "error"),
    ('{"msg":"a long message that comes before the level field","severity": "WARNING"}', "warn"),
    ("    at com.shop.Checkout.pay(Checkout.java:41)", "none"),
])
def test_finds_the_level(parse, line, level):
    assert level_of(parse(line + "\n")) == level


@pytest.mark.parametrize("line", [
    "2024-01-21 10:00:01 INFO Finished with 0 errors",
    "2024-01-21 10:00:01 INFO Retrying after error from server",
    "2024-01-21 10:00:01 WARN The word ERROR is in this warning",
    "2024-01-21 10:00:01 INFO GET /error.html 200",
])
def test_the_word_error_in_a_message_is_not_an_error(parse, line):
    assert parse(line + "\n")["error_count"] == 0


def test_groups_the_same_problem_with_different_details(parse):
    report = parse(
        "2024-01-21 10:00:01 ERROR Payment 41 failed for 'ana', request 7f3a9c1e\n"
        "2024-01-21 10:00:02 INFO ok\n"
        "2024-01-21 10:00:03 ERROR Payment 9077 failed for 'ben', request 00bb12aa\n"
        "2024-01-21 10:00:04 ERROR Disk full\n"
    )
    assert report["groups"] == [
        {"pattern": "Payment # failed for '*', request #", "count": 2, "first_line": 1, "last_line": 3},
        {"pattern": "Disk full", "count": 1, "first_line": 4, "last_line": 4},
    ]


@pytest.mark.parametrize("line", [
    '{"level":"error","msg":"Disk 4 full","host":"web1"}',
    '{"message": "Disk 4 full", "level": "error"}',
    'ts=2024-01-21T10:00:01Z level=error msg="Disk 4 full" host=web1',
])
def test_groups_structured_logs_by_their_message(parse, line):
    assert parse(line + "\n")["groups"][0]["pattern"] == "Disk # full"


def test_an_apostrophe_does_not_start_a_quote(parse):
    report = parse("2024-01-21 10:00:01 ERROR Can't open the user's file\n")
    assert report["groups"][0]["pattern"] == "Can't open the user's file"


def test_counts_each_hour_in_time_order(parse):
    report = parse(
        "2024-01-21 11:00:01 ERROR late\n"
        "2024-01-21T10:59:59 ERROR early\n"
        "2024-01-21 10:00:00 INFO fine\n"
    )
    assert report["hours"] == [
        {"hour": "2024-01-21 10:00", "lines": 2, "errors": 1},
        {"hour": "2024-01-21 11:00", "lines": 1, "errors": 1},
    ]


def test_a_very_long_line_is_still_one_line(parse):
    report = parse("2024-01-21 10:00:01 ERROR " + "é" * 50_000 + "\n2024-01-21 10:00:02 INFO ok\n")
    assert report["total_lines"] == 2
    assert report["error_count"] == 1
    assert "\ufffd" not in report["errors"][0]["text"]


def test_empty_file_and_missing_last_newline(parse):
    assert parse("")["total_lines"] == 0
    assert parse("2024-01-21 10:00:01 ERROR last")["errors"][0]["line"] == 1


def test_awkward_text_is_still_valid_json(parse):
    report = parse(b'2024-01-21 10:00:01 ERROR "a\\b"\t\x00\x01 caf\xc3\xa9 \xff\xed\xa0\x80\r\n')
    text = report["errors"][0]["text"]
    assert "café" in text and "\ufffd" in text


def test_random_bytes_never_break_it(parse):
    rng = random.Random(7)
    pieces = [b"ERROR", b" ", b"\n", b"'", b'"', b"level=", b"2024-01-21 10:", b":", b"\x00", b"[", b"error", b"{", b" msg=", b'"level":', b'"msg":', b"\\"]
    for _ in range(150):
        noise = b"".join(rng.choice(pieces) if rng.random() < 0.7 else rng.randbytes(3) for _ in range(300))
        report = parse(noise)
        assert sum(report["levels"].values()) == report["total_lines"]
        assert sum(g["count"] for g in report["groups"]) <= report["error_count"]


def test_limits_what_it_lists_but_not_what_it_counts(parse):
    log = "".join(f"2024-01-21 10:00:01 ERROR problem {'abcdefghij'[i % 10] * 3}\n" for i in range(50))
    report = parse(log, "--top", "3", "--lines", "5")
    assert (len(report["groups"]), len(report["errors"])) == (3, 5)
    assert (report["group_count"], report["error_count"]) == (10, 50)


def test_stops_adding_groups_at_the_limit(parse):
    def word(i):
        return "".join("ghijklmnop"[int(d)] for d in str(i))

    report = parse("".join(f"2024-01-21 10:00:01 ERROR {word(i)}\n" for i in range(20_100)))
    assert report["group_count"] == 20_000
    assert report["ungrouped_errors"] == 100
    assert report["error_count"] == 20_100


@pytest.mark.parametrize("arguments, code", [
    ([], 2), (["--top", "x", "a.log"], 2), (["--nope", "a.log"], 2), (["a.log", "b.log"], 2),
    (["/no/such/file.log"], 1), (["/tmp"], 1),
])
def test_says_so_when_it_cannot_run(arguments, code):
    result = subprocess.run([PARSER, *arguments], capture_output=True)
    assert result.returncode == code
    assert result.stderr
