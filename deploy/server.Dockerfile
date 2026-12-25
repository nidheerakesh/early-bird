# The API, the worker and the migrations. Build it from the top folder of the repository:
#   docker build -f deploy/server.Dockerfile .
FROM python:3.13.18-slim-trixie@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f AS build
WORKDIR /build
COPY server/pyproject.toml deploy/server-requirements.txt ./
RUN python -m venv /venv \
 && python -c "import tomllib; print(*tomllib.load(open('pyproject.toml', 'rb'))['project']['dependencies'], sep='\n')" > wanted.txt \
 && /venv/bin/pip install --no-cache-dir --only-binary :all: -r wanted.txt -c server-requirements.txt

FROM python:3.13.18-slim-trixie@sha256:8ecf205d1da0963036b80808e1d91b2a92c6eb305ecf9e663b5b4934e33d0f1f
RUN useradd --uid 10001 --user-group --no-create-home --shell /usr/sbin/nologin app \
 && install -d -o app -g app -m 0700 /data/resumes
COPY --from=build /venv /venv
COPY server/alembic.ini /srv/
COPY server/migrations /srv/migrations
COPY server/app /srv/app
# MALLOC_ARENA_MAX keeps a process with many threads from holding on to memory it has freed.
ENV PATH=/venv/bin:$PATH PYTHONPATH=/srv PYTHONUNBUFFERED=1 PYTHONDONTWRITEBYTECODE=1 MALLOC_ARENA_MAX=2
RUN python -m compileall -q /srv/app /srv/migrations
WORKDIR /srv
USER app
# The app reads the caller's address itself, so uvicorn must not guess it. Its access log would
# show paths and query strings.
CMD ["uvicorn", "app.main:app", "--host", "0.0.0.0", "--port", "8000", \
     "--no-proxy-headers", "--no-access-log", "--no-server-header", "--timeout-graceful-shutdown", "20"]
