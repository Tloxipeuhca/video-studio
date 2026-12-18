# Web page of video-studio (docs/web.md). The image holds the code only: videos, statistics, settings
# and the secret socket are mounted at run time (compose.yaml). No vault and no secret inside.
FROM python:3.13-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 VS_RUNTIME=docker
WORKDIR /app
COPY requirements.txt .
RUN pip install --no-cache-dir --disable-pip-version-check -r requirements.txt && mkdir videos stats run
COPY VERSION ./
COPY tools ./tools
COPY config ./config
HEALTHCHECK --interval=60s --timeout=5s --start-period=10s \
  CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8235/healthz', timeout=4)"
CMD ["python", "tools/web/server.py"]
