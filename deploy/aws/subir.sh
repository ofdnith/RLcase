#!/usr/bin/env bash
# Sobe (ou atualiza) o case na EC2: Postgres, pipeline, API e Caddy com HTTPS.
# Rodar na pasta do repositório: bash deploy/aws/subir.sh
# Na primeira vez pergunta o domínio, o usuário e a senha do app e grava tudo no .env.
set -euo pipefail
cd "$(dirname "$0")/../.."

COMPOSE=(sudo docker compose -f docker-compose.yml -f deploy/aws/docker-compose.aws.yml)

if [ ! -d dados/dados ]; then
  echo "Não achei os dados em $(pwd)/dados/dados. Envie-os antes (deploy/aws/enviar.sh faz isso)." >&2
  exit 1
fi

umask 077
if [ ! -f .env ]; then
  echo "Primeira vez: vou criar o .env (fica só nesta máquina)."
  read -rp "Domínio (ex.: meucase.duckdns.org): " DOMINIO
  [ -n "$DOMINIO" ] || { echo "O domínio é obrigatório." >&2; exit 1; }
  cat > .env <<ENV
POSTGRES_USER=rlcase
POSTGRES_PASSWORD=$(openssl rand -hex 24)
POSTGRES_DB=rlcase
DADOS_DIR=./dados
API_BIND=127.0.0.1
API_PORTA=8000
DOMINIO=${DOMINIO}
ENV
  echo ".env criado."
fi

# Usuário e senha do app. Para trocar: apague as linhas APP_USUARIO e APP_SENHA_HASH do .env e rode de novo.
if ! grep -q '^APP_SENHA_HASH=' .env; then
  read -rp "Usuário para entrar no app: " APP_USUARIO
  read -rsp "Senha para entrar no app: " APP_SENHA; echo
  [ -n "$APP_USUARIO" ] && [ -n "$APP_SENHA" ] || { echo "Usuário e senha são obrigatórios." >&2; exit 1; }
  HASH=$(sudo docker run --rm public.ecr.aws/docker/library/caddy:2-alpine caddy hash-password --plaintext "$APP_SENHA")
  sed -i '/^APP_USUARIO=/d' .env
  printf "APP_USUARIO=%s\nAPP_SENHA_HASH='%s'\n" "$APP_USUARIO" "$HASH" >> .env
fi

echo "==> Construindo e subindo (a primeira vez leva alguns minutos)"
"${COMPOSE[@]}" up -d --build

echo "==> Situação dos serviços"
"${COMPOSE[@]}" ps -a
DOMINIO=$(grep '^DOMINIO=' .env | cut -d= -f2)
echo
echo "Pronto. Abra https://${DOMINIO} (o certificado pode levar 1 minuto na primeira vez)."
echo "Logs: ${COMPOSE[*]} logs -f caddy api pipeline"
