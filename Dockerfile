FROM python:3.12-slim

RUN apt-get update && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

RUN pip install --no-cache-dir uv

WORKDIR /app
COPY . /app
RUN uv sync --frozen --no-dev --extra local --extra mcp

ENV FREE_ELEVENLABS_HOST=127.0.0.1 \
    FREE_ELEVENLABS_PORT=8790

EXPOSE 8790
HEALTHCHECK --interval=30s --timeout=5s \
    CMD python -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8790/health')" || exit 1

CMD ["uv", "run", "--no-sync", "free-elevenlabs", "serve"]
