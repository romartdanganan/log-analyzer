# Log analyzer

Send the name of a log file to a web API, and get back every line that has an error in it. A small C program does the reading, and a Python (Flask) API runs it and returns the result as JSON.

```
client  ->  Python API (Flask)  ->  C parser  ->  log file
```

## Why C for the reading

Reading is the slow part, so it's the part written in C. On a 499 MB log file the C parser took about 0.5 seconds, and the same loop in Python took about 2.5 seconds, so C was close to 5 times faster. Both read one line at a time, so memory use stays small however big the file is.

## Run it

You need Docker.

```bash
docker compose build
docker compose up
```

Then, in another terminal:

```bash
pip install requests
python test_api.py
```

To use the parser on its own, you only need GCC and Make:

```bash
cd parser
make
make run
```

## The API

`POST /analyze` with the name of a file in `logs/`:

```json
{ "log_file": "sample.log" }
```

It returns the parser's output:

```json
{
  "success": true,
  "log_file": "sample.log",
  "environment": "Docker",
  "output": "=== C Parser Started ===\n[ERROR] Line 3: ..."
}
```

`GET /` says whether the service is running.

## Limits

- It looks for the words `ERROR` and `error`, and nothing cleverer.
- It's a learning project that runs Flask's debug server, so don't put it on the open internet.

## What's where

| Folder | What it holds |
| :-- | :-- |
| `parser/` | The C program |
| `api/` | The Flask API |
| `logs/` | A sample log file |
