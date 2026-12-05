#!/usr/bin/env bash
# Roda no seu computador (Mac/Linux), na pasta do case que tem dados/dados e rlcase.tar.gz.
# Copia o código e os dados para a EC2, instala o Docker e sobe tudo.
#   bash enviar.sh <IP-da-EC2> <caminho-da-chave.pem>
# Os dados vão direto do seu computador para a EC2 por SSH: nunca passam pelo GitHub.
set -euo pipefail

IP=${1:?uso: bash enviar.sh <IP-da-EC2> <chave.pem>}
CHAVE=${2:?uso: bash enviar.sh <IP-da-EC2> <chave.pem>}
cd "$(dirname "$0")"

[ -d dados/dados ] || { echo "Rode na pasta do case (precisa de dados/dados)." >&2; exit 1; }
[ -f rlcase.tar.gz ] || { echo "Falta rlcase.tar.gz (o código) nesta pasta." >&2; exit 1; }
chmod 400 "$CHAVE"

SSH=(ssh -i "$CHAVE" -o StrictHostKeyChecking=accept-new "ubuntu@$IP")
TMP=$(mktemp -d)
trap 'rm -rf "$TMP"' EXIT

echo "==> Empacotando os dados"
COPYFILE_DISABLE=1 tar -czf "$TMP/dados.tgz" --exclude '.DS_Store' -C dados dados

echo "==> Enviando código e dados para $IP"
scp -i "$CHAVE" -o StrictHostKeyChecking=accept-new rlcase.tar.gz "$TMP/dados.tgz" "ubuntu@$IP:~/"
"${SSH[@]}" 'set -e; mkdir -p RLcase/dados; tar -xzf rlcase.tar.gz -C RLcase; tar -xzf dados.tgz -C RLcase/dados; rm rlcase.tar.gz dados.tgz'

echo "==> Preparando a máquina e subindo o case"
"${SSH[@]}" -t 'cd RLcase && sudo bash deploy/aws/instalar.sh && bash deploy/aws/subir.sh'
