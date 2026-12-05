#!/usr/bin/env bash
# Roda NA EC2, como root, enviado pelo workflow de deploy via SSM (sem SSH).
# O workflow põe antes deste arquivo: BUCKET, CODIGO, DOMINIO, APP_AUTH, APP_USUARIO e APP_SENHA_HASH.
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
mkdir -p "$BASE/dados-s3"
aws s3 sync "s3://$BUCKET/dados/" "$BASE/dados-s3/" --delete --only-show-errors --exclude "*.DS_Store"
# Aceita a pasta enviada com ou sem um nível a mais (dados/ ou dados/dados/): procura onde está previsao/.
ORIGEM=$(find "$BASE/dados-s3" -maxdepth 3 -type d -name previsao -printf '%h\n' | head -1)
if [ -z "$ORIGEM" ]; then
  echo "ERRO: não achei a pasta previsao/ dentro de s3://$BUCKET/dados/. Conteúdo:" >&2
  find "$BASE/dados-s3" -maxdepth 3 | head -30 >&2
  exit 1
fi
rm -rf "$APP/dados/dados"
mkdir -p "$APP/dados/dados"
cp -a "$ORIGEM/." "$APP/dados/dados/"
echo "Dados prontos ($(find "$APP/dados/dados" -type f | wc -l) arquivos, origem ${ORIGEM#"$BASE"/dados-s3})"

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
APP_AUTH=${APP_AUTH}
APP_USUARIO=${APP_USUARIO}
APP_SENHA_HASH='${APP_SENHA_HASH}'
ENV

echo "==> Subindo (o pipeline roda de novo a cada deploy; é idempotente)"
cd "$APP"
COMPOSE=(docker compose -p rlcase --env-file "$BASE/.env" -f docker-compose.yml -f deploy/aws/docker-compose.aws.yml)

# Se algo falhar, mostra o que importa (a saída do SSM é curta, então o progresso do build fica de fora).
diagnostico() {
  echo "==> FALHOU. Situação dos serviços:" >&2
  "${COMPOSE[@]}" ps -a >&2 || true
  for s in pipeline api caddy postgres; do
    echo "--- logs: $s" >&2
    "${COMPOSE[@]}" logs --no-color --tail 40 "$s" >&2 || true
  done
  free -m >&2 || true
  df -h / >&2 || true
}
trap diagnostico ERR

"${COMPOSE[@]}" --progress quiet build
"${COMPOSE[@]}" --progress quiet up -d --force-recreate --remove-orphans
trap - ERR
"${COMPOSE[@]}" ps -a
docker image prune -f >/dev/null
echo "==> Pronto: https://${DOMINIO}"
