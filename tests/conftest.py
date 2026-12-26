import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
PARSER = ROOT / "parser" / "build" / "parser"
sys.path.insert(0, str(ROOT / "api"))


@pytest.fixture
def parse(tmp_path):
    """Write some log text to a file, run the C parser on it and return the report."""

    def run(text, *options):
        log = tmp_path / "test.log"
        log.write_bytes(text if isinstance(text, bytes) else text.encode())
        result = subprocess.run([PARSER, "--json", *options, log], capture_output=True)
        assert result.returncode == 0, result.stderr.decode()
        return json.loads(result.stdout)

    return run
