#!/usr/bin/env bash
set -euo pipefail
cd "$(dirname "$0")"
sudo apt-get update
sudo apt-get install -y docker.io docker-compose-v2 docker-buildx postgresql-client openssl
sudo systemctl start docker
sudo docker compose version
umask 077
if [[ ! -e .env ]]; then
  printf 'POSTGRES_PASSWORD=%s\n' "$(openssl rand -hex 32)" > .env
fi
sudo docker compose config --quiet
sudo docker compose build api
sudo docker compose up -d --wait db
sudo docker compose run --rm --no-deps api python -c "from app.database import engine; print(engine.connect().exec_driver_sql('SELECT version()').scalar())"
