# Log Analyzer

A high-performance log analysis system combining C's speed for parsing with Python's flexibility for API orchestration.

## Architecture
```
┌─────────────┐         ┌──────────────┐         ┌─────────────┐
│   Client    │ ──HTTP─→│  Python API  │ ──exec─→│  C Parser   │
│  (Browser)  │←─ JSON──│   (Flask)    │←─stdout─│   (Native)  │
└─────────────┘         └──────────────┘         └─────────────┘
```

## Why C for Parsing?

- **10-100x faster** file I/O compared to Python
- **Zero GC pauses** - consistent performance
- **Low memory footprint** - processes files larger than RAM

## Project Structure
```
log-analyzer/
├── api/           # Python Flask REST API
├── parser/        # C-based log parser
│   ├── src/       # C source files
│   └── build/     # Compiled binaries
├── logs/          # Sample log files
└── test_api.py    # Integration tests
```

## Getting Started

### Prerequisites

- GCC compiler (MinGW on Windows)
- Python 3.8+

### Build & Run

**1. Compile the C parser:**
```bash
cd parser
gcc -Wall -Wextra -O2 src/parser.c -o build/parser.exe  # Windows
cd ..
```

**2. Set up Python API:**
```bash
cd api
python -m venv venv
.\venv\Scripts\activate  # Windows
pip install -r requirements.txt
python main.py
```

**3. Test the system:**
```bash
python test_api.py
```

## API Endpoints

### `POST /analyze`

Analyze a log file for errors.

**Request:**
```json
{
  "log_file": "sample.log"
}
```

**Response:**
```json
{
  "success": true,
  "output": "=== Parsing Complete ===\nErrors found: 3",
  "log_file": "sample.log"
}
```
## Running with Docker

**Prerequisites:**
- Docker Desktop installed and running

**Quick Start:**
```bash
# Build containers (first time only)
docker compose build

# Run the system
docker compose up

# In a new terminal, test the API
python test_api.py
```

**Useful Docker commands:**
```bash
# Run in background (detached mode)
docker compose up -d

# View logs
docker compose logs -f api

# Stop containers
docker compose down

# Rebuild after code changes
docker compose down -v
docker compose build --no-cache
docker compose up

# Execute commands inside containers
docker exec -it log-analyzer-api bash
docker exec -it log-analyzer-parser sh
```

**Architecture:**
- API container (Python/Flask) - Orchestrates requests
- Parser container (C/GCC) - High-performance log parsing
- Shared volumes for logs and compiled binaries
## Roadmap

- [ ] Multi-threading in C parser for parallel processing
- [ ] Redis caching for repeated queries
- [ ] WebSocket support for real-time streaming
- [ ] Machine learning anomaly detection
- [X] Docker containerization
- [ ] Prometheus metrics export

## Performance

Current benchmarks (1GB log file):
- C Parser: ~2.5 seconds
- Python equivalent: ~45 seconds

## License

MIT