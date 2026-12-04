"""Gera e executa notebooks/analise_erro.ipynb (o notebook fica salvo com as saídas, legível no GitHub).

Uso:  python -m analise.gerar_notebook      (depois de `python -m pipeline`)
"""

from pathlib import Path

import nbformat
from nbclient import NotebookClient

RAIZ = Path(__file__).resolve().parent.parent
DESTINO = RAIZ / "notebooks" / "analise_erro.ipynb"

md = nbformat.v4.new_markdown_cell
code = nbformat.v4.new_code_cell

CELULAS = [
    md("""# O que explica o erro da previsão de produtividade?

Este notebook é gerado por `python -m analise.gerar_notebook` e lê o banco criado por `python -m pipeline`.
Ele usa só os **pares válidos** da base consolidada (mesma regra da acurácia: `docs/premissas.md`, itens 12 a 18).

Métrica: **WAPE** = Σ|previsto − realizado| / Σ realizado. **Viés %** = Σ(previsto − realizado) / Σ realizado
(> 0: a previsão ficou acima do realizado).

Cada fator é marcado como conhecido **antes** do dia (poderia entrar na previsão) ou só **depois** (explica o erro,
mas não pode ser usado para prever)."""),
    code("""import duckdb, pandas as pd, matplotlib.pyplot as plt
from pipeline import config
from analise import explica_erro  # aplica o estilo dos gráficos

AZUL, LARANJA = "#257de0", "#f47230"
con = duckdb.connect(str(config.DB_PATH), read_only=True)
q = lambda sql: con.execute(sql).df()
fator = lambda f: q(f"SELECT faixa, n, wape, vies_pct FROM analysis.erro_por_fator WHERE fator = '{f}' ORDER BY ordem")
pct = lambda df: df.style.format({"wape": "{:.1%}", "vies_pct": "{:+.1%}", "n": "{:,.0f}"}).hide(axis="index")"""),
    md("""## 1. Quais fatores mais separam erros altos de baixos?

Amplitude = diferença de WAPE entre a pior e a melhor faixa de cada fator (só faixas com ≥ 100 pares)."""),
    code("""amp = q("SELECT fator, conhecido, menor_wape, maior_wape, amplitude, faixa_melhor, faixa_pior "
        "FROM analysis.amplitude_por_fator ORDER BY amplitude DESC")
amp.style.format({"menor_wape": "{:.1%}", "maior_wape": "{:.1%}", "amplitude": "{:.1%}"}).hide(axis="index")"""),
    md("""## 2. O erro piorou com o tempo (deriva)

O fator que mais separa é o **mês**: o erro caiu até novembro e disparou em dezembro e janeiro, junto com um
**viés positivo** (a previsão passou a ficar sistematicamente acima do realizado)."""),
    code("""mensal = fator("mes")
fig, ax = plt.subplots(figsize=(7, 3.5))
ax.plot(mensal["faixa"], mensal["wape"] * 100, marker="o", ms=5, lw=2, color=AZUL, label="WAPE")
ax.plot(mensal["faixa"], mensal["vies_pct"] * 100, marker="o", ms=5, lw=2, color=LARANJA, label="viés")
ax.axhline(0, color="#9ca3af", lw=0.8); ax.set_ylabel("% do volume realizado")
ax.set_title("Erro por mês da data-alvo"); ax.legend(frameon=False); plt.show()
pct(mensal)"""),
    code("""por_terminal = q('''
    SELECT terminal, date >= DATE '2025-12-01' AS dez_jan, count(*) n,
           sum(erro_abs) / sum(realizado) wape, sum(erro) / sum(realizado) vies_pct
    FROM analysis.base_erro GROUP BY ALL''')
por_terminal = por_terminal.pivot(index="terminal", columns="dez_jan", values=["wape", "vies_pct", "n"])
por_terminal.columns = [f"{m}_{'dez_jan' if p else 'ate_nov'}" for m, p in por_terminal.columns]
por_terminal = por_terminal[por_terminal["n_dez_jan"] >= 100].sort_values("vies_pct_dez_jan", ascending=False)
por_terminal.style.format("{:.1%}", subset=[c for c in por_terminal.columns if not c.startswith("n_")])"""),
    md("""A piora de dezembro/janeiro aparece em **quase todos os terminais grandes**, e quase sempre com viés positivo:
não é um terminal isolado, é uma mudança de regime que o modelo de previsão não acompanhou (sazonalidade de fim de
ano/entressafra, mudança operacional ou modelo sem re-treino). Parte de janeiro é inflada pelo último dia (13/01),
com realizado provavelmente incompleto (53% de zeros)."""),
    md("## 3. Horizonte: antecedência custa pouco depois do D1"),
    code("""h = fator("horizonte")
fig, ax = plt.subplots(figsize=(7, 3))
ax.bar(h["faixa"], h["wape"] * 100, color=AZUL, width=0.6)
for x, y in zip(h["faixa"], h["wape"] * 100): ax.annotate(f"{y:.1f}%", (x, y), ha="center", va="bottom", fontsize=8)
ax.set_title("WAPE por horizonte (dias de antecedência)"); ax.set_ylabel("WAPE %"); plt.show()"""),
    md("""## 4. Volume: terminais e dias de baixa produtividade erram mais (em %)

Quando a produtividade prevista ou o número de descargas é baixo, o erro relativo é maior. Parte disso é
matemática (o mesmo erro absoluto pesa mais sobre um volume pequeno), parte é real: dias de baixa operação são
mais irregulares."""),
    code("pct(fator('previsto'))"),
    code("pct(fator('unload_count'))"),
    md("""## 5. Tempo ocioso: o sinal de "dia anormal" (conhecido só depois)

Nos extremos de tempo ocioso o erro explode: perto de 0 h e perto de 24 h (terminal parado o dia todo, com
realizado ~1,7 contra previsão ~5,9). Isso indica que **paradas e interrupções não estão no modelo**."""),
    code("""ocioso = q('''SELECT floor(avg_idle_time_hours / 3) * 3 AS faixa_h, count(*) n,
                     avg(realizado) realizado_medio, avg(previsto) previsto_medio,
                     sum(erro_abs) / sum(realizado) wape, sum(erro) / sum(realizado) vies_pct
              FROM analysis.base_erro GROUP BY 1 ORDER BY 1''')
ocioso.style.format({"wape": "{:.1%}", "vies_pct": "{:+.1%}", "realizado_medio": "{:.1f}",
                     "previsto_medio": "{:.1f}"}).hide(axis="index")"""),
    md("## 6. Chuva e fila: efeito pequeno"),
    code("pct(fator('chuva_d0'))"),
    code("pct(fator('fila_sum'))"),
    md("""## 7. Modelo explicativo (validação temporal)

Um modelo de árvores tenta prever o **erro relativo** de cada previsão (limitado a 200%). Treina com datas-alvo
até 30/11/2025 e testa em dez/jan. A importância por permutação mede quanto o erro do modelo piora ao embaralhar
cada fator no período de teste."""),
    code("""explica_erro.main()
resumo = pd.read_csv(config.OUTPUT_DIR / "analise/resumo_modelos.csv")
resumo.style.format({"mae_referencia": "{:.3f}", "mae_modelo": "{:.3f}", "ganho": "{:+.0%}"}).hide(axis="index")"""),
    code("""from IPython.display import Image, display
display(Image(str(config.OUTPUT_DIR / "analise/importancia_todos.png")))
display(Image(str(config.OUTPUT_DIR / "analise/importancia_antes.png")))"""),
    md("""## Conclusões

1. **Deriva temporal é o principal problema.** O WAPE caiu para ~18% em out/nov e subiu para 27% em dezembro e
   49% em janeiro, com viés de +10% e +22%. O modelo passou a superestimar em quase todos os terminais grandes.
   Isso pede monitoramento contínuo (o alerta do Bloco 1) e re-treino/recalibração.
2. **Paradas e anomalias operacionais explicam a maior parte do erro** (tempo ocioso é, de longe, o fator mais
   importante no modelo com todos os fatores, que reduz o erro em ~20%). Não é algo que o modelo conheça de antemão,
   o que sugere integrar **sinais de parada programada/manutenção** e um tratamento de dias atípicos.
3. **Com o que se sabe antes do dia, o erro é quase imprevisível** (ganho de ~1% sobre a média). As variáveis
   disponíveis (índices de descarga, saldo fiscal, volume) já estão sendo aproveitadas, então melhorar a previsão
   exige **dados novos**, não só ajuste do modelo.
4. **Volume baixo erra mais em %**: avaliar terminais pequenos também em MAE e não só em WAPE.
5. **Chuva, fim de semana e reprocessamento** têm efeito pequeno no erro agregado.
6. **Horizonte**: o salto é do D0 para o D1; depois o erro estabiliza perto de 23%."""),
]


def main() -> None:
    nb = nbformat.v4.new_notebook(cells=CELULAS)
    nb.metadata["kernelspec"] = {"name": "python3", "display_name": "Python 3", "language": "python"}
    DESTINO.parent.mkdir(exist_ok=True)
    NotebookClient(nb, timeout=600, kernel_name="python3", resources={"metadata": {"path": str(RAIZ)}}).execute()
    nbformat.write(nb, DESTINO)
    print(f"Notebook executado e salvo em {DESTINO}")


if __name__ == "__main__":
    main()
