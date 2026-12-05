# Imagem do pipeline e da API (mesmo código, comandos diferentes no docker-compose.yml).
FROM public.ecr.aws/docker/library/python:3.12-slim

ENV PYTHONDONTWRITEBYTECODE=1 PYTHONUNBUFFERED=1 PIP_NO_CACHE_DIR=1
WORKDIR /app

COPY requirements.txt requirements-api.txt ./
RUN pip install -r requirements-api.txt

COPY pipeline ./pipeline
COPY sql ./sql
COPY api ./api
COPY web ./web

# Usuário sem privilégios: se alguém explorar a API, não ganha root no container.
RUN useradd --create-home --uid 1000 rlcase && mkdir -p /app/output && chown rlcase /app/output
USER rlcase

EXPOSE 8000
CMD ["uvicorn", "api.main:app", "--host", "0.0.0.0", "--port", "8000"]
