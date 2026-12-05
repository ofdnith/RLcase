"""Formatos de resposta da API. Servem de contrato e aparecem na documentação em /docs."""

from datetime import date

from pydantic import BaseModel, Field


class Saude(BaseModel):
    status: str
    backend: str = Field(description="duckdb (local) ou postgres (Docker/AWS)")
    linhas_base_reconstruida: int
    linhas_base_consolidada: int
    ultima_data: date | None


class Metricas(BaseModel):
    n: int = Field(description="Pares previsão × realizado válidos")
    wape: float | None = Field(description="Soma dos erros absolutos / soma do realizado (0,225 = 22,5%)")
    mae: float | None = Field(description="Erro absoluto médio, na unidade da produtividade")
    vies: float | None = Field(description="Erro médio (previsto − realizado); positivo = superestima")
    vies_pct: float | None = Field(description="Soma dos erros / soma do realizado")
    rmse: float | None


class MetricasHorizonte(Metricas):
    horizonte: int


class MetricasTerminal(Metricas):
    terminal: str
    amostra_suficiente: bool = Field(description="n ≥ 30; abaixo disso fica fora do ranking e do alerta")


class MetricasTerminalHorizonte(MetricasTerminal):
    horizonte: int


class Acuracia(BaseModel):
    geral: Metricas
    por_horizonte: list[MetricasHorizonte]


class Cobertura(BaseModel):
    linhas: int
    validos: int
    sem_previsao: int
    sem_realizado: int
    realizado_negativo: int
    realizado_zero: int


class AlertaAtivo(BaseModel):
    terminal: str
    em_alerta_desde: date
    data_referencia: date
    dias: int
    situacao: str = Field(description="novo (menos de 3 dias) ou confirmado")
    wape_base: float = Field(description="WAPE dos 60 dias anteriores à janela recente")
    wape_recente: float = Field(description="WAPE dos últimos 14 dias")
    piora_pp: float = Field(description="wape_recente − wape_base (0,10 = 10 p.p.)")
    vies_pct_recente: float | None
    n_recente: int
    n_base: int


class AlertaCronico(BaseModel):
    terminal: str
    em_alerta_desde: date
    data_referencia: date
    dias: int
    situacao: str = Field(description="novo (menos de 3 dias) ou confirmado")
    motivo: str = Field(description="erro alto, viés persistente ou os dois")
    wape_recente: float | None = Field(description="WAPE dos últimos 14 dias")
    wape_geral: float | None = Field(description="WAPE geral do modelo (todos os terminais) até a data")
    vies_pct_recente: float | None
    pct_dias_mesmo_lado: float | None = Field(description="Fração dos dias em que a previsão errou para o mesmo lado")
    n_recente: int


class EpisodioCronico(BaseModel):
    terminal: str
    inicio: date
    fim: date
    dias: int
    pior_wape_recente: float | None


class Episodio(BaseModel):
    terminal: str
    inicio: date
    fim: date
    dias: int
    wape_base_no_inicio: float | None
    pior_wape_recente: float | None


class ParametrosAlerta(BaseModel):
    janela_recente_dias: int
    janela_base_dias: int
    min_pares_recente: int
    min_pares_base: int
    fator_piora: float
    piora_minima_pp: float
    dias_para_confirmar: int
    fator_cronico: float = Field(description="Erro crônico: WAPE 14 dias >= fator × WAPE geral")
    vies_cronico_min: float = Field(description="Erro crônico: |viés %| mínimo")
    pct_dias_mesmo_lado_min: float = Field(description="Erro crônico: fração mínima de dias errando para o mesmo lado")


class Alertas(BaseModel):
    data_referencia: date | None
    parametros: ParametrosAlerta
    ativos: list[AlertaAtivo]
    cronicos: list[AlertaCronico] = Field(description="Terminais em erro crônico (fora da degradação)")


class PontoSerie(BaseModel):
    date: date
    wape_recente: float | None
    wape_base: float | None
    vies_pct_recente: float | None
    n_recente: int | None
    n_base: int | None
    em_alerta: bool
    wape_geral: float | None = None
    em_alerta_cronico: bool | None = None


class TerminalResumo(BaseModel):
    terminal: str
    wape: float | None
    vies_pct: float | None
    n: int
    amostra_suficiente: bool
    em_alerta: bool
    em_alerta_desde: date | None
    wape_recente: float | None = Field(description="WAPE dos últimos 14 dias na data de referência")
    wape_base: float | None = Field(description="WAPE dos 60 dias anteriores")
    n_recente: int | None = Field(description="Pares válidos nos últimos 14 dias")
    em_erro_cronico: bool = False
    erro_cronico_desde: date | None = None
    motivo_cronico: str | None = None


class MetricasMes(BaseModel):
    mes: date
    n: int
    wape: float | None
    vies_pct: float | None


class AcuraciaRecente(BaseModel):
    data_referencia: date | None
    wape_recente: float | None
    wape_base: float | None
    vies_pct_recente: float | None
    n_recente: int


class PontoPrevistoRealizado(BaseModel):
    date: date
    previsto: float | None
    realizado: float | None
    status: str


class TerminalDetalhe(BaseModel):
    terminal: str
    acuracia: MetricasTerminal | None
    por_horizonte: list[MetricasTerminalHorizonte]
    cobertura: Cobertura | None
    alerta: AlertaAtivo | None
    episodios: list[Episodio]
    erro_cronico: AlertaCronico | None = None
    episodios_cronico: list[EpisodioCronico] = []


class PaginaBase(BaseModel):
    versao: str
    total: int
    limite: int
    offset: int
    linhas: list[dict] = Field(description="Linhas da base, com as 23 colunas do enunciado")


class Checagem(BaseModel):
    fase: str
    nome: str
    nivel: str = Field(description="bloqueia ou avisa")
    violacoes: int


class ItemConsistencia(BaseModel):
    item: str
    valor: int
    leitura: str


class Qualidade(BaseModel):
    checagens: list[Checagem]
    consistencia: list[ItemConsistencia]


class FaixaFator(BaseModel):
    fator: str
    conhecido: str = Field(description="antes (sabido na hora da previsão) ou depois")
    faixa: str | None
    ordem: str | None
    n: int
    wape: float | None
    vies_pct: float | None
    mae: float | None


class AmplitudeFator(BaseModel):
    fator: str
    conhecido: str
    menor_wape: float | None
    maior_wape: float | None
    amplitude: float | None
    faixa_melhor: str | None
    faixa_pior: str | None


class Analise(BaseModel):
    amplitude: list[AmplitudeFator]
    faixas: list[FaixaFator]
