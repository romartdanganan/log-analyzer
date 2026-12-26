# Stage 1: compile the C parser, on the same Debian release that stage 2 runs on
FROM gcc:13-bookworm AS parser
COPY parser/ /parser/
RUN make -C /parser clean all

# Stage 2: the Python API, with only the finished parser copied in
FROM python:3.12-slim-bookworm
WORKDIR /app
ENV PYTHONUNBUFFERED=1 PARSER_PATH=/app/bin/parser LOGS_DIR=/app/logs

COPY api/requirements.txt .
RUN pip install --no-cache-dir -r requirements.txt
COPY --from=parser /parser/build/parser /app/bin/parser
COPY api/ /app/api/
COPY logs/ /app/logs/

RUN useradd --no-create-home app
USER app
EXPOSE 5000
CMD ["gunicorn", "--chdir", "/app/api", "--bind", "0.0.0.0:5000", "--workers", "2", "--timeout", "60", "main:app"]
