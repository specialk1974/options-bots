# Runs the bots and dashboard on a Linux server. See deploy/CLOUD.md.
FROM python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    OPTIONSBOTS_HOME=/data OPTIONSBOTS_SERVER=1 \
    OPTIONSBOTS_HOST=0.0.0.0 OPTIONSBOTS_PORT=8000

WORKDIR /app
COPY requirements-server.txt .
RUN pip install --no-cache-dir -r requirements-server.txt

COPY . .
RUN useradd --create-home --uid 1000 bots && mkdir -p /data && chown bots:bots /data
USER bots
VOLUME /data
EXPOSE 8000

HEALTHCHECK --interval=60s --timeout=5s --start-period=60s --retries=3 \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8000/healthz', timeout=4)"

CMD ["python", "run.py", "--server"]
