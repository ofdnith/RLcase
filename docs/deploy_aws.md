# Deploy na AWS (bônus)

Coloca o case no ar numa única EC2, com HTTPS e senha. É o deploy **enxuto** do que construímos, e não a
arquitetura ideal de produção do [Bloco 2](arquitetura.md). Ele roda o mesmo `docker-compose.yml` da Opção B e
acrescenta o Caddy na frente.

```
Internet ──443──> EC2 (Ubuntu 24.04, t3.micro, us-east-2)
                   └─ docker compose
                       ├─ caddy     HTTPS automático (Let's Encrypt) + usuário e senha
                       ├─ api       FastAPI + app web, só em 127.0.0.1
                       ├─ pipeline  roda uma vez: DuckDB -> Postgres
                       └─ postgres  sem porta exposta
```

## Custo

O custo fica em torno de **US$ 13 por mês**, descontado do crédito da conta:

| Item | Preço | Por mês |
|---|---|---|
| EC2 t3.micro | US$ 0,0104/h | ~US$ 7,60 |
| Disco gp3 de 20 GB | US$ 0,08/GB | ~US$ 1,60 |
| IPv4 público (Elastic IP) | US$ 0,005/h | ~US$ 3,65 |

- DuckDNS e Let's Encrypt são gratuitos.
- Um alerta no AWS Budgets avisa se o gasto passar de US$ 10.
- Ao terminar, **encerre** (terminate) a instância e **libere** o Elastic IP. Um Elastic IP parado também é cobrado.

## Como os dados chegam lá

Os dados do case **não estão no repositório**. O `deploy/aws/enviar.sh` roda no seu computador e faz três coisas:

1. Empacota `dados/dados`.
2. Copia o pacote para a EC2 por SSH (scp), junto com o código.
3. Na própria EC2, roda `instalar.sh` (Docker e swap) e `subir.sh` (o compose).

Os dados vão do seu computador direto para a máquina, sem passar pelo GitHub. Na EC2 eles ficam montados só para
leitura no container do pipeline.

## Passo a passo no console (uma vez)

1. **Alerta de custo.** Billing and Cost Management > Budgets > Create budget > template *Monthly cost budget*.
   Valor de US$ 10 e o seu e-mail.
2. **Região.** No canto superior direito do console, escolha **US East (Ohio) us-east-2**.
3. **Instância.** EC2 > Launch instance:
   - **Nome:** `case-produtividade`.
   - **Imagem (AMI):** Ubuntu Server 24.04 LTS (x86).
   - **Tipo:** t3.micro (marcado como elegível ao nível gratuito).
   - **Key pair:** *Create new key pair*, RSA, formato `.pem`. Guarde o arquivo e **não** coloque no repositório.
   - **Network settings > Edit**, com *Create security group* e três regras:
     - SSH (22), origem **My IP**;
     - HTTP (80), origem Anywhere (o Let's Encrypt usa essa porta para emitir o certificado);
     - HTTPS (443), origem Anywhere.
   - **Storage:** 20 GB gp3.
   - Clique em *Launch instance*.
4. **IP fixo.** EC2 > Elastic IPs > Allocate. Depois, em *Actions > Associate*, escolha a instância.
   Anote o IP.
5. **Domínio grátis.** Em <https://www.duckdns.org>, entre com Google ou GitHub e crie um subdomínio
   (ex.: `meucase`). No campo *current ip*, coloque o Elastic IP e clique em *update ip*.
   Como o IP é fixo, isso só precisa ser feito uma vez.
6. **Instância antiga.** Se ainda existir a EC2 de teste com nginx, encerre-a (*Instance state > Terminate*) para
   não gastar crédito.

## Subir o case (no Terminal do seu computador)

Na pasta do case, que tem `dados/dados`, `rlcase.tar.gz` (o código) e `enviar.sh`, rode:

```bash
bash enviar.sh <ELASTIC-IP> ~/Downloads/<sua-chave>.pem
```

Na primeira vez, o script pergunta três coisas:

- o domínio (ex.: `meucase.duckdns.org`);
- o usuário do app;
- a senha do app.

Ele grava o `.env` só na EC2, com uma senha aleatória para o Postgres. O primeiro build leva de 5 a 10 minutos. No
fim, abra `https://<seu-dominio>` e entre com o usuário e a senha.

Para gerar `rlcase.tar.gz` a partir de um clone do repositório, rode `git archive -o rlcase.tar.gz HEAD`.

## Operação

Os comandos abaixo rodam na EC2. Para entrar nela: `ssh -i <chave.pem> ubuntu@<ELASTIC-IP>`.

| Para | Comando (na pasta `~/RLcase`) |
|---|---|
| Ver se está tudo de pé | `sudo docker compose -f docker-compose.yml -f deploy/aws/docker-compose.aws.yml ps -a` |
| Ver logs | o mesmo, trocando `ps -a` por `logs -f caddy api pipeline` |
| Atualizar código ou dados | rodar `enviar.sh` de novo; o `.env` e o banco são mantidos e o pipeline é idempotente |
| Trocar usuário ou senha do app | apagar as linhas `APP_USUARIO` e `APP_SENHA_HASH` do `.env` e rodar `bash deploy/aws/subir.sh` |
| Desligar tudo | `... down` na EC2 e, no console, terminar a instância e liberar o Elastic IP |

## Segurança, em resumo

- **SSH:** só a partir do seu IP, com chave e sem senha.
- **Portas abertas:** só 80 e 443. A porta 80 apenas redireciona para HTTPS.
- **Serviços internos:** a API escuta só em 127.0.0.1 e o Postgres não expõe porta.
- **Acesso ao app:** protegido por usuário e senha (bcrypt no Caddy). Só `/api/saude` fica aberto, para checagem.
- **Segredos:** ficam no `.env` da EC2, com permissão 600. Nenhum segredo vai para o Git.
- **Máquina:** atualizações de segurança automáticas (unattended-upgrades) e logs do Docker com limite de tamanho.

O CI testa essa mesma pilha a cada push, com `localhost` como domínio: confere o HTTPS, a senha e o
redirecionamento da porta 80.
