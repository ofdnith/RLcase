# Bloco 2: arquitetura de produção

> **Esta é a arquitetura IDEAL de produção, não a do que foi construído no case.** No case, o mesmo SQL roda
> em DuckDB local (Opção A) e o serving sobe com Docker Compose (Opção B). A tabela
> [Do case à produção](#do-case-à-produção) mostra o que muda de uma para a outra.

Os diagramas foram feitos no draw.io: o arquivo editável é [arquitetura.drawio](arquitetura.drawio) (página HLD e página LLD), e os PNGs abaixo são exportados dele.

Premissas do enunciado: as seis fontes chegam todo dia, em horários diferentes, e o pipeline de origem pode
reprocessar dias passados a qualquer momento. A preferência é por AWS.

## HLD: visão geral

![HLD](img/arquitetura_hld.png)

O fluxo, em uma frase: **cada arquivo que chega dispara uma execução do pipeline, que acrescenta na raw,
recalcula só o que aquele arquivo afetou, checa a qualidade antes de publicar e atualiza a API, o app e os
alertas.**

## LLD: detalhe

![LLD](img/arquitetura_lld.png)

## Decisões e alternativas descartadas

### Ingestão orientada a eventos, uma execução por vez

As fontes chegam em horários diferentes, então um job agendado num horário fixo ou espera a última fonte
(e atrasa tudo) ou roda com dados faltando. Por isso cada arquivo dispara o pipeline assim que chega
(S3 → EventBridge → SQS FIFO). A fila FIFO com um único grupo de mensagens garante que duas execuções não
mexam nas mesmas chaves ao mesmo tempo. Com esse volume (alguns MB por dia), processar em série não é
gargalo. Um agendamento diário (EventBridge Scheduler) fecha o dia e reavalia os alertas mesmo que nenhuma
fonte tenha chegado, o que também detecta **fonte atrasada**.

*Descartado:* Kinesis/streaming, porque os dados são arquivos diários e não eventos contínuos.

### Idempotência e reprocessamento

É a mesma lógica já implementada e testada no case (`tests/test_incremental.py`), só trocando o motor:

| Camada | Regra | No case | Na produção |
|---|---|---|---|
| raw | só acrescenta; hash SHA-256 impede carregar o mesmo arquivo duas vezes | `raw.cargas` no DuckDB | DynamoDB com escrita condicional + S3 com Object Lock |
| staging | por chave, vale a carga mais recente | SQL no DuckDB | o mesmo SQL no Athena, por partição |
| core | MERGE só nas chaves afetadas | `MERGE` do DuckDB | `MERGE` do Iceberg pelo Athena |
| consolidada | versão vigente pelo `ingestion_ts`, não pela ordem de chegada | idem | idem |

Um reprocessamento é só mais um arquivo. Ele entra como carga nova, a staging fica com a versão nova, o
MERGE atualiza aquelas chaves, e métricas e alertas são recalculados para a janela afetada. Para o alerta,
um dia reprocessado muda o WAPE móvel dos 73 dias seguintes (14 da janela recente + 60 da base − 1).

### Armazenamento em camadas: S3 + Apache Iceberg

O Iceberg dá ao S3 o que o DuckDB dá no case: `MERGE`, transação e esquema. Os snapshots também permitem
**voltar no tempo**, para responder "o que o app mostrava no dia X" numa auditoria.

A qualidade segue o padrão *write-audit-publish*, implementado com o que o Athena faz com certeza:

1. **Write**: o core novo das chaves afetadas é calculado numa tabela temporária (`CREATE TABLE AS`).
2. **Audit**: as checagens bloqueantes rodam nessa tabela temporária, junto com o core atual.
3. **Publish**: só se tudo passar, um `MERGE` leva essas chaves para a tabela final, numa transação do Iceberg.
   A tabela temporária é apagada.

*Descartado:* branches do Iceberg (gravar num branch de auditoria e avançar o principal). É o jeito mais elegante,
mas é recurso do Spark e de outros motores; a documentação do Athena não mostra suporte. Ficaria para quando o
processamento migrar para Glue/Spark.

*Descartado:* Redshift como armazenamento principal, porque com esse volume é caro para ficar ligado e o
lake atende. O Postgres fica só para o serving.

### Processamento: Athena + Step Functions

O SQL do case foi escrito em SQL padrão justamente para migrar. Athena é serverless, cobra por dado lido
(aqui, centavos) e roda o mesmo SQL com mudanças pequenas de dialeto. O Step Functions orquestra os passos,
com retentativa, desvio em caso de falha e histórico visual de cada execução.

*Descartado:*
- **Glue/Spark**: é para volumes muito maiores, e aqui seria só custo e tempo de inicialização.
- **MWAA (Airflow)**: tem custo fixo alto para um pipeline. Passa a valer a pena quando houver dezenas de
  pipelines.
- **dbt**: é uma evolução natural para organizar o SQL em modelos com testes e linhagem, e roda no Athena
  (dbt-athena).

### Qualidade: o que bloqueia e o que só avisa

O critério é o mesmo do case (`pipeline/qualidade.py`). **Bloqueia** o que deixaria a base errada para todo
mundo: chave duplicada, conflito na mesma carga, horizonte fora de 0 a 7, base com número de linhas diferente
da previsão e arquivo fora do contrato. Nesses casos, publicar errado é pior que atrasar. **Avisa** o que é
um fato do dado e deve aparecer na análise, não ser escondido: previsão nula, realizado negativo ou zerado,
realizado sem execução e fonte atrasada.

Quando um bloqueio falha, nada é publicado, o app continua com a versão anterior e o time de dados é avisado.
Os avisos ficam em `quality.checagens`, com histórico por carga, e estão disponíveis na API (`/api/qualidade`) e no relatório em `output/qualidade/`.

### Serving: API, interface e alerta

- **RDS PostgreSQL** só com as tabelas de consumo, publicadas numa transação (como `pipeline/publicar.py`
  já faz no case). A API não consulta o lake direto, porque o Athena tem latência de segundos e cobra por
  consulta.
- **API FastAPI no ECS Fargate**, a mesma imagem do case, só leitura, atrás de um ALB.
- **App estático em S3 + CloudFront**, com login, WAF e cache curto. Os dados mudam poucas vezes por dia.
- **Alertas pelo SNS** (e-mail, Teams). Cada episódio gera uma mensagem quando nasce e outra quando é
  confirmado, sem repetir todo dia.

*Descartado:* App Runner ou Lambda para a API. Ambos funcionam, mas o Fargate mantém o mesmo contêiner do
case e não tem partida a frio.

### Segurança

- Contas separadas para dev e prod.
- VPC privada com endpoints para S3, Athena, ECR e Secrets Manager. O banco não tem acesso público.
- Um papel IAM por componente, com o mínimo necessário, e permissão por tabela e coluna no Lake Formation.
- Criptografia com KMS em S3, RDS, SQS e SNS. Senhas no Secrets Manager com rotação. CloudTrail e GuardDuty
  ligados.
- No CI/CD, o GitHub acessa a AWS por **OIDC**, sem chave de acesso guardada.

### Entrega (CI/CD)

1. **Pull request**: ruff, pytest com dados sintéticos (como o CI atual), `terraform plan` comentado no PR.
2. **Merge na main**: build da imagem, scan no ECR, deploy em dev e uma execução do pipeline com dados
   sintéticos de ponta a ponta.
3. **Aprovação manual**, depois `terraform apply` em prod e atualização do ECS sem parar o serviço.

A infraestrutura fica toda em Terraform, e os SQLs do pipeline são versionados com o código e publicados
junto.

### Operação

O CloudWatch recebe os logs de cada passo e métricas do pipeline: linhas por camada, checagens que falharam,
duração e atraso de cada fonte. Há alarmes para falha do pipeline, mensagem na DLQ e fonte que não chegou no
horário esperado.

## Do case à produção

| Peça | No case (construído) | Na produção (ideal) |
|---|---|---|
| Chegada dos arquivos | pasta `dados/` ou `--lote` | S3 landing + EventBridge + SQS FIFO |
| Registro de cargas | `raw.cargas` no DuckDB | DynamoDB (escrita condicional) |
| Motor SQL | DuckDB | Athena sobre Iceberg |
| Orquestração | `python -m pipeline` | Step Functions |
| Qualidade | `pipeline/qualidade.py` | os mesmos SQLs como passos da máquina de estados, rodando numa tabela temporária antes do MERGE (write-audit-publish) |
| Serving | Postgres em Docker + FastAPI (uvicorn) | RDS + ECS Fargate + ALB |
| App | servido pela API | S3 + CloudFront, com login e WAF |
| Alertas | tabelas `alerts.*` e tela do app | as mesmas tabelas + SNS |
| CI/CD | GitHub Actions: lint, testes, compose | + OIDC, Terraform, ECR, deploy dev e prod |

## Custo

Com alguns MB por dia, o lake, o Athena, o Step Functions, as Lambdas e o SQS custam centavos por mês. O
custo fixo vem do serving que fica ligado: RDS, Fargate, ALB e NAT. Para reduzir, há três caminhos: RDS
pequeno ou Aurora Serverless, uma só tarefa do Fargate fora do horário comercial e endpoints da VPC no lugar
do NAT.
