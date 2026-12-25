# EarlyBird

A desktop app for students at one college. It lists internships, entry-level jobs, hackathons and competitions that match a student's batch and branch, fills in application forms from saved details, and keeps a record of every application.

It has three parts: a server that someone at the college runs, a Linux app, and a Chrome extension. The student always reviews a form and submits it themselves. Each person's profile, resumes and applications are kept apart in the database.

**Status:** being built, not yet launched. [TASKS.md](TASKS.md) shows what is finished.

## Guides

- [Install the app](docs/install-app.md)
- [Run a server on Azure](docs/server-on-azure.md), and its [backups](docs/backups.md)
- [Where openings come from, and adding sources](docs/sources.md)
- [Security, and how to report a problem](docs/security.md)
- [Making a release](docs/releases.md)
- [How the project is built](docs/building.md)

## Run it for development

You need Docker, [uv](https://docs.astral.sh/uv/), Node 22, and Rust with [what Tauri needs on Linux](https://v2.tauri.app/start/prerequisites/).

Start a database that holds nothing real:

```sh
docker run -d --name openings-dev -p 127.0.0.1:5433:5432 -e POSTGRES_HOST_AUTH_METHOD=trust postgres:17
```

Run the server's tests. They make their own database and remove it.

```sh
cd server
uv venv && uv pip install -e '.[dev]'
.venv/bin/pytest
```

Run the server. The first command makes the tables and the `app_rw` role, the second a sign-in that belongs to it.

```sh
export MIGRATION_DATABASE_URL=postgresql+psycopg://postgres@localhost:5433/postgres
.venv/bin/alembic upgrade head
docker exec openings-dev psql -U postgres -c "CREATE ROLE dev LOGIN PASSWORD 'dev' IN ROLE app_rw"

export DATABASE_URL=postgresql+psycopg://dev:dev@localhost:5433/postgres
export ENVIRONMENT=development ALLOWED_EMAIL_DOMAIN=college.example
export RESUME_KEY=$(.venv/bin/python -c 'from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())')
.venv/bin/python -m app.cli create-admin you@college.example
.venv/bin/uvicorn app.main:app --reload
```

Run the app's screens in a browser, against that server:

```sh
cd desktop
npm ci
npm run dev
```

`npm run tauri dev` starts the real app instead. The extension is built with `npm ci && npm run build` in `extension/`.

[docs/building.md](docs/building.md) has the rules every change follows. To try the whole server as it runs in real use, with a backup and a restore, run `deploy/tests/stack`.

## Licence

[MIT](LICENSE)
