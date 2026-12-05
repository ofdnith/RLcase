#!/usr/bin/env bash
# Roda NA EC2, como root, enviado pelo workflow de deploy via SSM (sem SSH).
# O workflow põe antes deste arquivo: BUCKET, CODIGO, DOMINIO, APP_USUARIO e APP_SENHA_HASH.
# Pode rodar quantas vezes for preciso: o banco e a senha do Postgres são mantidos.
set -euo pipefail
export PATH="$PATH:/snap/bin" HOME=/root

# Na primeira vez, espera a máquina terminar de inicializar (cloud-init usa o apt).
cloud-init status --wait >/dev/null 2>&1 || true

BASE=/opt/rlcase
APP=$BASE/app
mkdir -p "$APP"

command -v aws >/dev/null 2>&1 || snap install aws-cli --classic

echo "==> Código: s3://$BUCKET/$CODIGO"
aws s3 cp "s3://$BUCKET/$CODIGO" "$BASE/codigo.tar.gz" --only-show-errors
find "$APP" -mindepth 1 -maxdepth 1 ! -name dados -exec rm -rf {} +
tar -xzf "$BASE/codigo.tar.gz" -C "$APP"
rm "$BASE/codigo.tar.gz"

bash "$APP/deploy/aws/instalar.sh"

echo "==> Dados: s3://$BUCKET/dados/ (montados só para leitura no pipeline)"
mkdir -p "$APP/dados/dados"
aws s3 sync "s3://$BUCKET/dados/" "$APP/dados/dados/" --delete --only-show-errors

umask 077
[ -s "$BASE/postgres.senha" ] || openssl rand -hex 24 > "$BASE/postgres.senha"
cat > "$BASE/.env" <<ENV
POSTGRES_USER=rlcase
POSTGRES_PASSWORD=$(cat "$BASE/postgres.senha")
POSTGRES_DB=rlcase
DADOS_DIR=./dados
API_BIND=127.0.0.1
API_PORTA=8000
DOMINIO=${DOMINIO}
APP_USUARIO=${APP_USUARIO}
APP_SENHA_HASH='${APP_SENHA_HASH}'
ENV

echo "==> Subindo (o pipeline roda de novo a cada deploy; é idempotente)"
cd "$APP"
COMPOSE=(docker compose -p rlcase --env-file "$BASE/.env" -f docker-compose.yml -f deploy/aws/docker-compose.aws.yml)
"${COMPOSE[@]}" up -d --build --force-recreate --remove-orphans
"${COMPOSE[@]}" ps -a
docker image prune -f >/dev/null
echo "==> Pronto: https://${DOMINIO}"
