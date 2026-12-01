FROM python:3.12-slim
ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 \
    LANES_HUB_DATA=/data LANES_HUB_HOST=0.0.0.0
WORKDIR /app
COPY pyproject.toml README.md ./
COPY lanes_hub ./lanes_hub
# The postgres extra is small and lets one image use either database (LANES_HUB_DATABASE_URL).
RUN pip install --no-cache-dir ".[postgres]" && useradd --system --uid 10001 --home-dir /data hub \
    && mkdir /data && chown hub /data
USER hub
VOLUME /data
EXPOSE 8765
HEALTHCHECK --interval=30s --timeout=3s CMD python -c "import urllib.request,sys; sys.exit(0 if urllib.request.urlopen('http://127.0.0.1:8765/healthz', timeout=2).status == 200 else 1)"
CMD ["lanes-hub", "serve"]
