# One image, two services (design section 5): `docker run earbrief web` serves
# the feed, the audio and the admin page, `docker run earbrief worker` makes the
# day's episode.
# Both console scripts are on the PATH, so the first argument picks the service.
#
#   docker build -t earbrief .
#   docker run -p 8000:8000 -e FEED_TOKEN=... -e PUBLIC_BASE_URL=... \
#       -e LISTEN_SALT=... -e ADMIN_TOKEN=... -e FORWARDED_ALLOW_IPS=<router> \
#       -e DATABASE_URL=... -v earbrief-audio:/data/audio earbrief web
#
# Behind the platform's router, FORWARDED_ALLOW_IPS tells uvicorn to trust its
# X-Forwarded-For. Without it, listen logging sees every listener as the router.
#   docker run -e LLM_PROVIDER=... -e TTS_PROVIDER=... -e DATABASE_URL=... \
#       -v earbrief-audio:/data/audio earbrief worker [--date YYYY-MM-DD | --dry-run]
#
# web and worker must mount the same volume at /data/audio: the worker writes
# episodes/<id>.mp3 there and web serves the file from there.

ARG PYTHON_VERSION=3.12

FROM python:${PYTHON_VERSION}-slim-bookworm AS build

COPY --from=ghcr.io/astral-sh/uv:0.11.3 /uv /usr/local/bin/uv

# Copy packages into the venv instead of linking them from uv's cache mount,
# which the runtime stage will not have.
ENV UV_LINK_MODE=copy \
    UV_COMPILE_BYTECODE=1 \
    UV_PYTHON_DOWNLOADS=never

WORKDIR /app

# Dependencies first, from the lockfile alone, so a source change does not
# reinstall them.
COPY pyproject.toml uv.lock ./
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev --no-install-project

# The project itself, installed editable on purpose. sources.DEFAULT_PATH,
# script.DEFAULT_VOICE_PATH and tts.DEFAULT_AUDIO_DIR resolve two directories
# up from the package (parents[2]), which is /app only while the code runs from
# /app/src; a wheel in site-packages would look for config/ in the wrong place.
COPY README.md alembic.ini ./
COPY src ./src
COPY migrations ./migrations
COPY config ./config
COPY prompts ./prompts
# The shared box's deploy files. deploy-box.sh pulls them out of the image it
# is deploying, so the box needs no checkout of this private repo
# (docs/shared-box.md). If the deploy needs another file, COPY it here and add
# its path to image.yml.
COPY box ./box
RUN --mount=type=cache,target=/root/.cache/uv \
    uv sync --locked --no-dev


FROM python:${PYTHON_VERSION}-slim-bookworm

# publish and tts shell out to ffmpeg and ffprobe; the worker refuses to start
# without them.
RUN apt-get update \
    && apt-get install -y --no-install-recommends ffmpeg \
    && rm -rf /var/lib/apt/lists/*

RUN useradd --system --uid 10001 --home-dir /app --shell /usr/sbin/nologin earbrief \
    && mkdir -p /data/audio \
    && chown earbrief:earbrief /data/audio

COPY --from=build --chown=earbrief:earbrief /app /app

WORKDIR /app

# AUDIO_DIR is set explicitly: its default is var/audio inside the source tree,
# which is neither a volume nor writable by the service user.
ENV PATH="/app/.venv/bin:${PATH}" \
    PYTHONUNBUFFERED=1 \
    AUDIO_DIR=/data/audio \
    HOST=0.0.0.0 \
    PORT=8000

USER earbrief

VOLUME ["/data/audio"]
EXPOSE 8000

CMD ["web"]
