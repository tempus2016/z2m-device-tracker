# Z2M Device Tracker without Supervisor, for Home Assistant Container (plain Docker).
# Build from the repository root: docker build -f docker/Dockerfile .
# The Python packages are the app image's: z2m_tracker/requirements.txt, checked against its hashes.
# The base image is pinned by digest, so a rebuilt tag can't change what is shipped; Dependabot bumps it.
FROM python:3.15-alpine3.23@sha256:32f06114a111c2467804d06194c5584f16804a78cfaf427fb1fcbb0b3391d0f1

COPY z2m_tracker/requirements.txt /tmp/requirements.txt
RUN apk add --no-cache tzdata \
    && pip install --no-cache-dir --require-hashes -r /tmp/requirements.txt \
    && rm /tmp/requirements.txt

COPY z2m_tracker/app /app

ENV PYTHONUNBUFFERED=1
VOLUME /data
EXPOSE 8099

HEALTHCHECK --interval=60s --timeout=5s --start-period=30s \
    CMD python3 -c "import urllib.request; urllib.request.urlopen('http://127.0.0.1:8099/login', timeout=4)"

CMD ["python3", "-u", "/app/main.py"]
