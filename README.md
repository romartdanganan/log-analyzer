# Log analyser

Give it a log file and it tells you what went wrong: how many errors there are, which ones keep repeating, and when they happened. A small C program does the reading, and a Python (Flask) API runs it and serves a web page.

![The web page reading a made-up shop log: 111 errors in 3,002 lines, with 61 of them in one hour, and a list of the most common errors](docs/web-page.png)

```
web page or script  ->  Python API (Flask)  ->  C parser  ->  log file
```

## Run it

You need Docker.

```bash
docker compose up --build
```

Then open [http://localhost:5000](http://localhost:5000) and choose a log file, or try one of the examples. Any `.log` file you put in `logs/` shows up on the page too.

To use the parser on its own, you need GCC and Make:

```
$ cd parser
$ make run
3002 lines, 2 fatal, 109 error, 153 warn, 2738 info

Most common errors (6 kinds)
     54 x  Database timed out after #ms, request #  (first on line 1543)
     24 x  Payment # declined for '*'  (first on line 92)
     ...

Worst hour: 2026-03-09 14:00, with 61 errors
```

## How it works

**Finding errors.** Searching for the word "error" gets it wrong: `INFO Finished with 0 errors` isn't an error. The parser looks for the level near the start of each line instead. It understands plain logs (`ERROR`, `[error]`, `error:`), `level=error` and JSON logs.

**Grouping them.** Numbers, ids and quoted names are swapped for `#` and `'*'`, so `Payment 41 failed for 'ana'` and `Payment 9077 failed for 'ben'` count as the same problem twice. The groups are kept in a hash table.

**Staying small.** It reads one line at a time and stops adding new groups at 20,000, so a huge file doesn't fill the memory.

**Staying safe.** The API only opens files inside the `logs/` folder, limits uploads to 50 MB, deletes each upload after reading it, and never lets text from a log run as code on the page.

## Is C worth it?

It's about 2.6 times faster than Python here. Both versions count levels, group errors and count errors by hour, and the test checks they agree before timing them.

| 200 MB log | Time | Speed |
| :-- | --: | --: |
| C | 0.80 s | 251 MB per second |
| Python | 2.11 s | 95 MB per second |

Median of 3 runs on a 4-core Linux machine. The Python version is simpler and only reads one log format, so the comparison leans in its favour. To run it yourself: `make -C parser`, then `python tools/benchmark.py`.

## The API

| Request | What it does |
| :-- | :-- |
| `POST /analyze` | Send a file in a form field called `file`, or JSON such as `{"log_file": "sample.log"}` |
| `GET /logs` | Lists the logs in the `logs/` folder |
| `GET /health` | Says whether the service is ready |

```bash
curl -F file=@my-app.log http://localhost:5000/analyze
```

## Tests

```bash
pip install -r requirements-dev.txt
make -C parser debug
pytest
```

They cover the parser, the API and awkward input such as random bytes, very long lines and attempts to read files outside `logs/`. `make debug` builds the parser with checks that stop it on any memory mistake. GitHub runs the tests on every push.

## Limits

- The chart by hour needs dates written like `2024-01-21 10:00:01`.
- There are no accounts or logins, so it's for your own computer or network, not the open internet.

## What's where

| Folder | What it holds |
| :-- | :-- |
| `parser/` | The C program |
| `api/` | The Flask API and the web page |
| `logs/` | Example logs, both made up |
| `tools/` | Makes the example log and runs the speed test |
| `tests/` | Tests for the parser and the API |
