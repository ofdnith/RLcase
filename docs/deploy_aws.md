# Deploy na AWS (bônus)

Coloca o case no ar numa única EC2, com HTTPS e senha, e o atualiza a cada merge na `main`. É o deploy **enxuto**
do que construímos, e não a arquitetura ideal de produção do [Bloco 2](arquitetura.md). Ele usa as mesmas
práticas do Bloco 2: GitHub Actions com OIDC, Terraform com estado no S3 e nenhuma chave guardada.

```
push na main ──> GitHub Actions (.github/workflows/deploy.yml)
                  ├─ OIDC ──> papel rlcase-github-deploy (sem access key)
                  ├─ Terraform ──> EC2 t3.micro + Elastic IP + security group (80/443) + papel da máquina
                  ├─ código empacotado ──> s3://rlcase-deploy-<conta>/codigo/
                  └─ SSM Run Command ──> EC2 (sem SSH, sem porta 22)
                                          ├─ baixa o código e sincroniza s3://.../dados/
                                          └─ docker compose: caddy (HTTPS + senha) -> api -> postgres
                                                             pipeline roda a cada deploy (idempotente)
```

## Custo

O custo fica em torno de **US$ 13 por mês**, descontado do crédito da conta.

| Item | Preço | Por mês |
|---|---|---|
| EC2 t3.micro, com crédito de CPU `standard` (nunca cobra extra) | US$ 0,0104/h | ~US$ 7,60 |
| Disco gp3 de 20 GB | US$ 0,08/GB | ~US$ 1,60 |
| IPv4 público (Elastic IP) | US$ 0,005/h | ~US$ 3,65 |

- **Centavos:** S3 (alguns MB), SSM Run Command, CloudFormation e o domínio (sslip.io ou DuckDNS) somados não chegam a US$ 0,10.
- **Alerta de custo:** a preparação cria um alerta no AWS Budgets em US$ 10.

## Preparação única (uns 10 minutos)

Tudo acontece na região **US East (Ohio) us-east-2**. Escolha-a no canto superior direito do console.

### 1. Base na AWS: uma stack de CloudFormation

O arquivo [`deploy/aws/bootstrap.yml`](../deploy/aws/bootstrap.yml) cria, de uma vez:

- o vínculo de confiança com o GitHub (provedor OIDC);
- o papel `rlcase-github-deploy`, que só a branch `main` deste repositório pode assumir;
- o bucket do estado do Terraform;
- o bucket de deploy (código e dados);
- o alerta de custo.

1. Abra o console da AWS e procure **CloudFormation**. Clique em **Create stack > With new resources (standard)**.
2. Marque **Choose an existing template** e **Upload a template file**, escolha o `bootstrap.yml` e clique em **Next**.
3. Em **Stack name**, digite `case-deploy`. Em **EmailAlerta**, coloque o seu e-mail e clique em **Next**.
4. Na página seguinte, não mude nada e clique em **Next**.
5. No fim, marque a caixa *I acknowledge that AWS CloudFormation might create IAM resources with custom names* e
   clique em **Submit**.
6. Espere o status ficar **CREATE_COMPLETE** (1 ou 2 minutos). Na aba **Outputs**, anote o valor de `PapelDeployArn`.

### 2. Dados do case: envio para o bucket privado

1. Ainda em **Outputs**, clique no link `LinkDoBucket`.
2. Clique em **Upload > Add folder** e escolha a pasta `dados` **de dentro** da pasta `dados` do case (a que tem os
   arquivos de previsão, realizado etc.).
3. Clique em **Upload**. No bucket deve aparecer a pasta `dados/`.

Os dados vão direto do seu computador para um bucket privado e criptografado, sem passar pelo GitHub. A EC2 só tem
permissão de leitura nesse bucket.

### 3. GitHub: uma variável e um secret

No repositório, abra **Settings > Secrets and variables > Actions**:

- Na aba **Variables**, clique em **New repository variable** e crie `AWS_ROLE_ARN` com o valor de `PapelDeployArn`.
- Na aba **Secrets**, clique em **New repository secret** e crie `APP_SENHA` com a senha que o avaliador vai usar
  para entrar no app. Só o hash bcrypt dessa senha vai para a máquina. **Sem esse secret, o app (e a API) ficam
  abertos**, sem senha.

Há três ajustes opcionais:

- a variável `APP_USUARIO` define o usuário do app (o padrão é `avaliador`);
- a variável `DUCKDNS_SUBDOMINIO` mais o secret `DUCKDNS_TOKEN` trocam o domínio por `<nome>.duckdns.org`.

Sem DuckDNS, o domínio é `<ip-com-traços>.sslip.io`, que funciona sem cadastro.

### 4. Primeiro deploy

Abra **Actions > deploy > Run workflow**. A primeira execução leva de 10 a 15 minutos: ela cria a máquina, instala o
Docker e constrói as imagens. No fim, o resumo da execução mostra o endereço do app. Dali em diante, cada merge na
`main` atualiza o app sozinho, em cerca de 5 minutos.

## Operação

- **Logs e situação:** em cada execução do workflow, o passo *Atualizar a aplicação na EC2* mostra a saída do
  `docker compose ps`.
- **Entrar na máquina, se precisar:** EC2 > a instância `rlcase-app` > **Connect > Session Manager**. Abre um
  terminal no navegador, sem chave e sem porta 22.
- **Atualizar os dados:** envie a pasta de novo para o bucket e rode o workflow **deploy** manualmente. O pipeline é
  idempotente.
- **Trocar a senha:** altere o secret `APP_SENHA` e rode o workflow **deploy**.
- **Tirar a senha:** apague o secret `APP_SENHA` e rode o workflow **deploy**. O endereço fica aberto a qualquer um
  que o tenha. O app só lê dados, mas o tráfego de terceiros entra na conta da AWS (transferência de saída).
- **Desligar o app:** rode **Actions > destruir-aws > Run workflow**, digitando `destruir`. Isso apaga a EC2, o
  Elastic IP, o security group e o papel da máquina.
- **Apagar tudo:** depois do `destruir-aws`, esvazie os dois buckets `rlcase-*` no S3 e apague a stack `case-deploy`
  no CloudFormation.

## Problemas comuns

**`Not authorized to perform sts:AssumeRoleWithWebIdentity`.** O papel não reconheceu o token do GitHub.
Repositórios criados a partir de 15/07/2026 usam o claim `sub` com IDs numéricos
(`repo:dono@id/nome@id:ref:refs/heads/main`). O `bootstrap.yml` aceita os dois formatos; os IDs padrão são os deste
repositório. Num fork ou num repositório recriado, troque `IdDonoGitHub` e `IdRepositorioGitHub` na stack. Os valores
saem de `https://api.github.com/repos/<dono>/<nome>` (campos `owner.id` e `id`).

## Segurança, em resumo

| Ponto | Como ficou |
|---|---|
| Credenciais da AWS no GitHub | Nenhuma. O OIDC gera credenciais temporárias, e só a `main` deste repositório assume o papel |
| Permissões do papel de deploy | EC2 só em us-east-2. IAM só no papel `rlcase-ec2`. SSM só para rodar comandos. S3 só nos dois buckets do case |
| Acesso à máquina | Sem SSH e sem porta 22. Administração pelo SSM (auditável no CloudTrail) |
| Portas abertas | Só 80 (redireciona para HTTPS) e 443. A API escuta só em 127.0.0.1 e o Postgres não expõe porta |
| Acesso ao app | Usuário e senha (bcrypt no Caddy) quando o secret `APP_SENHA` existe; sem ele, aberto. `/api/saude` fica sempre aberto |
| Dados | Bucket privado, criptografado, com bloqueio de acesso público. Nunca no repositório |
| Segredos na máquina | `.env` com permissão 600, gerado a cada deploy. A senha do Postgres é aleatória e mantida entre deploys |
| Máquina | IMDSv2 obrigatório, disco criptografado, atualizações de segurança automáticas, logs do Docker com limite |

O CI valida tudo isso sem tocar na conta:

- `terraform validate` e `cfn-lint` sobre a infraestrutura;
- `shellcheck` nos scripts;
- a pilha da AWS sobe com `localhost` como domínio e o CI confere o HTTPS, a senha e o redirecionamento da porta 80.

## O que ficaria diferente em produção

A versão de produção é a do [Bloco 2](arquitetura.md). A diferença principal é que lá a aplicação roda em ECS
Fargate atrás de um ALB, e não numa EC2 única. Também haveria:

- imagens no ECR, construídas no CI, em vez de construídas na máquina;
- RDS no lugar do Postgres em container;
- Cognito no lugar da senha simples;
- permissões de IAM mais finas que `ec2:*` restrito à região.
