"""O que explica o erro da previsão? Modelo explicativo com validação temporal.

Lê `analysis.base_erro` do banco gerado pelo pipeline e treina um modelo de árvores
(HistGradientBoosting) para prever o tamanho do erro relativo de cada previsão. A importância por
permutação, medida no período de teste, mostra quais fatores mais explicam o erro.

Dois cenários:
* "todos os fatores": inclui fatores conhecidos só depois do dia (chuva observada, fila, tempo ocioso).
  Responde "o que explica o erro?".
* "só fatores conhecidos antes": o que estaria disponível no momento da previsão.
  Responde "o que poderia entrar no modelo de previsão para errar menos?".

Uso:  python -m analise.explica_erro      (depois de `python -m pipeline`)
Saídas em output/analise/.
"""

from pathlib import Path

import duckdb
import matplotlib

matplotlib.use("Agg")
import matplotlib.pyplot as plt  # noqa: E402

plt.rcParams.update({"axes.spines.top": False, "axes.spines.right": False, "axes.edgecolor": "#9ca3af",
                     "axes.grid": True, "grid.color": "#e5e7eb", "grid.linewidth": 0.6,
                     "axes.titlesize": 11, "font.size": 9})
import numpy as np  # noqa: E402
import pandas as pd  # noqa: E402
from sklearn.ensemble import HistGradientBoostingRegressor  # noqa: E402
from sklearn.inspection import permutation_importance  # noqa: E402
from sklearn.metrics import mean_absolute_error  # noqa: E402

from pipeline import config  # noqa: E402

SAIDA = config.OUTPUT_DIR / "analise"
CORTE_TESTE = pd.Timestamp("2025-12-01")  # treina antes, testa a partir daqui (validação temporal)
SEMENTE = 42

FATORES_ANTES = ["horizonte", "fim_de_semana", "dia_semana_num", "terminal_cod", "previsto", "unload_count",
                 "horas", "saldo_fiscal_ponderado_descarga", "indice_descarga_d_1", "chuva_d_1"]
FATORES_DEPOIS = ["chuva_d0", "chuva_d1", "indice_descarga_d1", "fila_sum", "carregando_sum", "max_tempo_fila",
                  "max_tempo_carregando", "avg_idle_time_hours"]


def carregar(db_path: Path = config.DB_PATH) -> pd.DataFrame:
    with duckdb.connect(str(db_path), read_only=True) as con:
        df = con.execute("SELECT * FROM analysis.base_erro ORDER BY date, terminal, horizonte").df()
    df["date"] = pd.to_datetime(df["date"])
    df["dia_semana_num"] = df["date"].dt.dayofweek
    df["terminal_cod"] = df["terminal"].str[1:].astype(int)
    # Alvo: erro absoluto relativo ao realizado, limitado a 200% para que dias de realizado ~0
    # (erro relativo infinito) não dominem o ajuste. A mesma escala do WAPE, linha a linha.
    df["erro_rel"] = (df["erro_abs"] / df["realizado"].where(df["realizado"] > 0)).clip(upper=2.0).fillna(2.0)
    return df


def treinar(df: pd.DataFrame, fatores: list[str]) -> dict:
    treino, teste = df[df["date"] < CORTE_TESTE], df[df["date"] >= CORTE_TESTE]
    categoricos = [f in ("terminal_cod", "dia_semana_num") for f in fatores]
    modelo = HistGradientBoostingRegressor(max_iter=300, learning_rate=0.05, max_leaf_nodes=15,
                                           min_samples_leaf=40, categorical_features=categoricos,
                                           random_state=SEMENTE)
    modelo.fit(treino[fatores], treino["erro_rel"])
    pred = modelo.predict(teste[fatores])
    base = np.full(len(teste), treino["erro_rel"].mean())  # referência: "o erro médio do passado"
    imp = permutation_importance(modelo, teste[fatores], teste["erro_rel"], n_repeats=10,
                                 random_state=SEMENTE, scoring="neg_mean_absolute_error")
    importancia = (pd.DataFrame({"fator": fatores, "importancia": imp.importances_mean,
                                 "desvio": imp.importances_std})
                   .sort_values("importancia", ascending=False))
    importancia["conhecido"] = np.where(importancia["fator"].isin(FATORES_ANTES), "antes", "depois")
    return {
        "n_treino": len(treino), "n_teste": len(teste),
        "mae_referencia": mean_absolute_error(teste["erro_rel"], base),
        "mae_modelo": mean_absolute_error(teste["erro_rel"], pred),
        "importancia": importancia,
    }


def grafico_importancia(imp: pd.DataFrame, titulo: str, destino: Path) -> None:
    imp = imp.head(10).iloc[::-1]
    cores = ["#257de0" if c == "antes" else "#f47230" for c in imp["conhecido"]]
    fig, ax = plt.subplots(figsize=(7, 4))
    ax.barh(imp["fator"], imp["importancia"], xerr=imp["desvio"], color=cores, height=0.6,
            error_kw={"ecolor": "#666666", "lw": 0.8})
    ax.set_title(titulo)
    ax.set_xlabel("piora do MAE ao embaralhar o fator (teste)")
    ax.legend(handles=[plt.Rectangle((0, 0), 1, 1, color="#257de0"), plt.Rectangle((0, 0), 1, 1, color="#f47230")],
              labels=["conhecido antes do dia", "só depois do dia"], loc="lower right", frameon=False)
    fig.tight_layout()
    fig.savefig(destino, dpi=120)
    plt.close(fig)


def main() -> None:
    SAIDA.mkdir(parents=True, exist_ok=True)
    df = carregar()
    resumo = []
    for nome, fatores in (("todos", FATORES_ANTES + FATORES_DEPOIS), ("antes", FATORES_ANTES)):
        r = treinar(df, fatores)
        r["importancia"].to_csv(SAIDA / f"importancia_{nome}.csv", index=False)
        grafico_importancia(r["importancia"], f"O que explica o erro ({nome} os fatores)" if nome == "todos"
                            else "Fatores conhecidos antes do dia", SAIDA / f"importancia_{nome}.png")
        ganho = 1 - r["mae_modelo"] / r["mae_referencia"]
        resumo.append({"cenario": nome, "n_treino": r["n_treino"], "n_teste": r["n_teste"],
                       "mae_referencia": r["mae_referencia"], "mae_modelo": r["mae_modelo"], "ganho": ganho})
        top = ", ".join(r["importancia"]["fator"].head(5))
        print(f"{nome:>6}: MAE do erro relativo {r['mae_referencia']:.3f} -> {r['mae_modelo']:.3f} "
              f"({ganho:+.0%}); top 5: {top}")
    pd.DataFrame(resumo).to_csv(SAIDA / "resumo_modelos.csv", index=False)

    # Evolução mensal do WAPE e do viés (deriva do modelo de previsão)
    mensal = (df.assign(mes=df["date"].dt.to_period("M").astype(str))
              .groupby("mes").apply(lambda g: pd.Series({
                  "n": len(g), "wape": g["erro_abs"].sum() / g["realizado"].sum(),
                  "vies_pct": g["erro"].sum() / g["realizado"].sum()}), include_groups=False)
              .reset_index())
    mensal.to_csv(SAIDA / "evolucao_mensal.csv", index=False)
    fig, ax = plt.subplots(figsize=(7, 3.5))
    ax.plot(mensal["mes"], mensal["wape"] * 100, marker="o", ms=5, lw=2, label="WAPE", color="#257de0")
    ax.plot(mensal["mes"], mensal["vies_pct"] * 100, marker="o", ms=5, lw=2, label="viés", color="#f47230")
    ax.set_ylabel("% do volume realizado")
    for x, y in zip(mensal["mes"].iloc[-1:], mensal["wape"].iloc[-1:] * 100, strict=True):
        ax.annotate(f"{y:.0f}%", (x, y), textcoords="offset points", xytext=(6, 0), va="center", color="#191919")
    ax.axhline(0, color="#9ca3af", lw=0.8)
    ax.set_title("Erro da previsão por mês da data-alvo")
    ax.legend(frameon=False)
    fig.tight_layout()
    fig.savefig(SAIDA / "evolucao_mensal.png", dpi=120)
    plt.close(fig)
    print(f"Saídas em {SAIDA}")


if __name__ == "__main__":
    main()
