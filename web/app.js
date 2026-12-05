/* Monitor de Produtividade: acompanhamento da acurácia das previsões e dos alertas por terminal.
   Página sem etapa de build: HTML + CSS + este arquivo + ECharts. Só conversa com a API (/api/...). */
"use strict";

const COR = {
  marinho: "#163762", azulClaro: "#56A4E0", painel: "#C0CCD3",
  serie: "#257de0", alerta: "#f47230", aqua: "#00b894",
  realizado: "#5b6f84", referencia: "#9aa0a6", grade: "#eef1f5", eixo: "#8a9bad", ok: "#16875f",
};
const SEQ = ["#e3eefb", "#b9d4f5", "#7fb0ec", "#3f86dc", "#1f5fb0", "#163762"];

const $ = (s, el = document) => el.querySelector(s);
const conteudo = $("#conteudo");

/* ---------------- dados ---------------- */
const cache = new Map();
function api(caminho) {
  if (!cache.has(caminho)) {
    cache.set(caminho, fetch("/api" + caminho).then(async (r) => {
      if (!r.ok) {
        const corpo = await r.json().catch(() => ({}));
        throw new Error(corpo.detail || `Erro ${r.status} em ${caminho}`);
      }
      return r.json();
    }).catch((e) => { cache.delete(caminho); throw e; }));
  }
  return cache.get(caminho);
}

/* ---------------- formatação ---------------- */
const nf = (c) => new Intl.NumberFormat("pt-BR", { minimumFractionDigits: c, maximumFractionDigits: c });
const pct = (x, c = 1) => (x == null || isNaN(x) ? "—" : nf(c).format(x * 100) + "%");
const pp = (x) => (x == null ? "—" : (x >= 0 ? "+" : "−") + nf(1).format(Math.abs(x) * 100) + " p.p.");
const num = (x, c = 0) => (x == null ? "—" : nf(c).format(x));
const sinal = (x, c = 1) => { if (x == null) return "—"; const t = nf(c).format(Math.abs(x) * 100); return (/^[0,]+$/.test(t) ? "" : x > 0 ? "+" : "−") + t + "%"; };
const MESES = ["jan", "fev", "mar", "abr", "mai", "jun", "jul", "ago", "set", "out", "nov", "dez"];
const dt = (s) => new Date(s + "T12:00:00");
const data = (s) => (s ? dt(s).toLocaleDateString("pt-BR") : "—");
const dataCurta = (s) => (s ? dt(s).toLocaleDateString("pt-BR", { day: "2-digit", month: "2-digit" }) : "—");
const mesAno = (s) => { const d = dt(s); return `${MESES[d.getMonth()]}/${String(d.getFullYear()).slice(2)}`; };
const somaDias = (s, n) => { const d = dt(s); d.setDate(d.getDate() + n); return d.toISOString().slice(0, 10); };
const diasEntre = (a, b) => Math.round((dt(b) - dt(a)) / 86400000);
function viesTexto(v) {
  if (v == null) return "sem dados";
  if (v > 0.05) return "prevendo para mais";
  if (v < -0.05) return "prevendo para menos";
  return "sem tendência";
}
function listaNatural(itens) {
  if (itens.length <= 1) return itens.join("");
  return itens.slice(0, -1).join(", ") + " e " + itens[itens.length - 1];
}
const esc = (s) => String(s ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
const info = (texto) => `<span class="info" data-dica="${esc(texto)}" tabindex="0">i</span>`;

/* ---------------- gráficos ---------------- */
let graficos = [];
const tooltipBase = {
  backgroundColor: COR.marinho, borderWidth: 0, padding: [8, 12],
  textStyle: { color: "#fff", fontSize: 12, fontFamily: "Open Sans" },
  extraCssText: "border-radius:8px;box-shadow:0 8px 24px rgba(22,55,98,.25);",
};
function grafico(el, opcao) {
  const g = echarts.init(el, null, { renderer: "svg" });
  g.setOption({
    animationDuration: 500,
    textStyle: { fontFamily: "Open Sans", color: COR.marinho },
    grid: { left: 8, right: 16, top: 24, bottom: 8, containLabel: true },
    ...opcao,
    tooltip: opcao.tooltip === false ? undefined : { ...tooltipBase, ...(opcao.tooltip || {}) },
  });
  graficos.push(g);
  return g;
}
const eixoCat = (dados, extra = {}) => ({
  type: "category", data: dados, axisTick: { show: false }, axisLine: { lineStyle: { color: COR.grade } },
  axisLabel: { color: COR.eixo, fontSize: 11.5 }, ...extra,
});
const eixoVal = (extra = {}) => ({
  type: "value", splitLine: { lineStyle: { color: COR.grade } },
  axisLabel: { color: COR.eixo, fontSize: 11.5, formatter: (v) => pct(v, 0) }, ...extra,
});
const eixoData = (extra = {}) => ({
  type: "time", axisLine: { lineStyle: { color: COR.grade } }, splitLine: { show: false },
  axisLabel: { color: COR.eixo, fontSize: 11.5, hideOverlap: true, formatter: (v) => { const d = new Date(v); return `${String(d.getDate()).padStart(2, "0")}/${String(d.getMonth() + 1).padStart(2, "0")}`; } },
  ...extra,
});
window.addEventListener("resize", () => graficos.forEach((g) => g.resize()));

/* faixas contínuas de dias em alerta, para sombrear nos gráficos */
function faixasAlerta(serie) {
  const faixas = []; let ini = null; let ant = null;
  for (const p of serie) {
    if (p.em_alerta && ini == null) ini = p.date;
    if (!p.em_alerta && ini != null) { faixas.push([ini, ant]); ini = null; }
    ant = p.date;
  }
  if (ini != null) faixas.push([ini, ant]);
  return faixas;
}
const sombraAlerta = (faixas) => ({
  silent: true, itemStyle: { color: "rgba(244,114,48,.12)" },
  data: faixas.map(([a, b]) => [{ xAxis: a }, { xAxis: somaDias(b, 1) }]),
});

/* ---------------- dicas (tooltip dos ícones "i") ---------------- */
const dica = $("#dica");
function mostrarDica(e) {
  const alvo = e.target.closest("[data-dica]");
  if (!alvo) return;
  dica.textContent = alvo.dataset.dica; dica.hidden = false;
  const r = alvo.getBoundingClientRect();
  const largura = Math.min(280, window.innerWidth - 24);
  dica.style.left = Math.max(12, Math.min(r.left - 12, window.innerWidth - largura - 12)) + "px";
  dica.style.top = r.bottom + 8 + "px";
}
document.addEventListener("mouseover", mostrarDica);
document.addEventListener("focusin", mostrarDica);
document.addEventListener("mouseout", (e) => { if (e.target.closest("[data-dica]")) dica.hidden = true; });
document.addEventListener("focusout", () => { dica.hidden = true; });

/* ---------------- componentes ---------------- */
function kpi({ rotulo, valor, rodape = "", ajuda = "" }) {
  return `<div class="card"><h3>${rotulo} ${ajuda ? info(ajuda) : ""}</h3>
    <div class="kpi-valor">${valor}</div><div class="kpi-rodape">${rodape}</div></div>`;
}
function deltaChip(recente, base) {
  if (recente == null || base == null) return "";
  const d = recente - base;
  const classe = Math.abs(d) < 0.02 ? "neutro" : d > 0 ? "pior" : "melhor";
  const seta = classe === "neutro" ? "■" : d > 0 ? "▲" : "▼";
  return `<span class="delta ${classe}">${seta} ${pp(d)}</span>`;
}
function seloTerminal(t) {
  if (t.em_alerta) {
    const dias = diasEntre(t.em_alerta_desde, DADOS_ATE) + 1;
    return dias >= 3 ? '<span class="selo alerta">Em alerta</span>' : '<span class="selo novo">Alerta novo</span>';
  }
  return t.amostra_suficiente ? '<span class="selo ok">Normal</span>' : '<span class="selo cinza">Poucos dados</span>';
}
function faixa({ titulo, texto, num, rotulo, sub }) {
  return `<section class="faixa entra"><div><h1>${titulo}</h1><p>${texto}</p></div>
    ${num != null ? `<div class="faixa-lado"><div class="faixa-num">${num}</div><div class="faixa-rot">${rotulo}</div></div>` : ""}
    </section>${sub ? `<div class="subfaixa">${sub}</div>` : ""}`;
}

/* ---------------- telas ---------------- */
let DADOS_ATE = null;

const acerto = (wape) => (wape == null ? null : Math.max(0, 1 - wape));
const pctAcerto = (wape) => (wape == null ? "—" : pct(acerto(wape), 0));

async function telaPainel() {
  const [alertas, acc, recente, mensal, terminais, qualidade] = await Promise.all([
    api("/alertas"), api("/acuracia"), api("/acuracia/recente"), api("/acuracia/mensal"), api("/terminais"), api("/qualidade"),
  ]);
  const ativos = alertas.ativos;
  const confirmados = ativos.filter((a) => a.situacao === "confirmado");
  const novos = ativos.filter((a) => a.situacao !== "confirmado");
  const monitorados = terminais.filter((t) => t.amostra_suficiente);
  const bloqueios = qualidade.checagens.filter((c) => c.nivel === "bloqueia" && c.violacoes > 0).length;
  const acAtual = acerto(recente.wape_recente);
  const acAntes = acerto(recente.wape_base);
  const queda = acAntes - acAtual;
  const vies = recente.vies_pct_recente;
  const meses = mensal.filter((m) => m.n >= 300);
  const melhorMes = meses.reduce((a, b) => (acerto(b.wape) > acerto(a.wape) ? b : a), meses[0]);
  const ultimoMes = meses.at(-1);

  let manchete;
  if (queda > 0.1) manchete = "A previsão perdeu confiabilidade nas últimas duas semanas";
  else if (queda < -0.05) manchete = "A previsão ficou mais confiável nas últimas duas semanas";
  else manchete = "A previsão segue estável";
  const sub = [
    `Acerto de ${pct(acAtual, 0)} nos últimos 14 dias, contra ${pct(acAntes, 0)} nos dois meses anteriores.`,
    ativos.length ? `${ativos.length} dos ${monitorados.length} terminais precisam de atenção.` : "Nenhum terminal precisa de atenção.",
    Math.abs(vies) > 0.05 ? `Na média, a previsão está ${pct(Math.abs(vies), 0)} ${vies > 0 ? "acima" : "abaixo"} do que acontece.` : "",
  ].join(" ");

  const acoes = [];
  if (melhorMes && ultimoMes && acerto(melhorMes.wape) - acerto(ultimoMes.wape) > 0.1) {
    acoes.push({ titulo: "Revisar o modelo de previsão", texto: `O acerto caiu de ${pctAcerto(melhorMes.wape)} em ${mesAno(melhorMes.mes)} para ${pctAcerto(ultimoMes.wape)} em ${mesAno(ultimoMes.mes)}. A queda é geral, não de um terminal só: indica mudança na operação que o modelo ainda não aprendeu.`, nivel: "alto" });
  }
  if (Math.abs(vies) > 0.1) {
    acoes.push({ titulo: vies > 0 ? "Planejar com margem abaixo da previsão" : "Planejar com margem acima da previsão", texto: `Nas últimas duas semanas a previsão ficou ${pct(Math.abs(vies), 0)} ${vies > 0 ? "acima" : "abaixo"} da produtividade realizada. Até o modelo ser ajustado, vale descontar essa diferença no planejamento.`, nivel: "medio" });
  }
  if (confirmados.length) {
    acoes.push({ titulo: `Acompanhar ${listaNatural(confirmados.map((a) => a.terminal))} de perto`, texto: `${confirmados.length > 1 ? "Estão" : "Está"} com a previsão bem pior que o normal há ${listaNatural(confirmados.map((a) => `${a.dias} dias (${a.terminal})`))}. Vale checar com a operação se houve parada, obra ou mudança de rotina.`, nivel: "alto", terminais: confirmados.map((a) => a.terminal) });
  }
  if (novos.length) {
    acoes.push({ titulo: `Observar ${listaNatural(novos.map((a) => a.terminal))}`, texto: `Entraram em alerta em ${data(novos[0].em_alerta_desde)}. Se continuar por mais ${alertas.parametros.dias_para_confirmar - novos[0].dias} ${alertas.parametros.dias_para_confirmar - novos[0].dias === 1 ? "dia" : "dias"}, o alerta fica confirmado.`, nivel: "medio", terminais: novos.map((a) => a.terminal) });
  }
  if (!acoes.length) acoes.push({ titulo: "Nenhuma ação necessária", texto: "Todos os terminais estão com a previsão dentro do padrão.", nivel: "ok" });

  const par = alertas.parametros;
  const situacao = (t) => {
    const a = ativos.find((x) => x.terminal === t.terminal);
    if (a) return a.situacao === "confirmado" ? "atencao" : "observar";
    if ((t.n_recente || 0) < par.min_pares_recente) return "semleitura";
    return "ok";
  };
  const ordemSit = { atencao: 0, observar: 1, ok: 2, semleitura: 3 };
  const ROT_SIT = { atencao: "atenção", observar: "observar", ok: "normal", semleitura: "sem avaliação recente" };
  const tiles = monitorados.map((t) => ({ ...t, sit: situacao(t) }))
    .sort((a, b) => ordemSit[a.sit] - ordemSit[b.sit] || (a.wape ?? 0) - (b.wape ?? 0));
  const contagem = Object.fromEntries(Object.keys(ordemSit).map((k) => [k, tiles.filter((t) => t.sit === k).length]));

  conteudo.innerHTML = `
    <section class="exec-topo entra">
      <div class="exec-manchete">
        <span class="exec-data">Situação em ${data(DADOS_ATE)} · última carga ${bloqueios ? "com falha" : "ok"}</span>
        <h1>${manchete}</h1>
        <p>${sub}</p>
      </div>
      <div class="exec-medidor">
        <div class="medidor" id="g-medidor"></div>
        <div class="medidor-rot">acerto da previsão<br><span>últimos 14 dias</span></div>
      </div>
    </section>

    <div class="grade g3 secao entra">
      <div class="card destaque">
        <h3>Acerto da previsão ${info("Acerto = 100% menos o erro percentual (WAPE). 80% de acerto quer dizer que, somando todos os dias e terminais, a previsão errou 20% da produtividade realizada.")}</h3>
        <div class="kpi-valor">${pct(acAtual, 0)}</div>
        <div class="kpi-rodape">${queda > 0.02 ? `<span class="delta pior">▼ ${num(queda * 100)} pontos</span>` : queda < -0.02 ? `<span class="delta melhor">▲ ${num(-queda * 100)} pontos</span>` : '<span class="delta neutro">estável</span>'} vs ${pct(acAntes, 0)} antes</div>
      </div>
      <div class="card destaque">
        <h3>Terminais em atenção</h3>
        <div class="kpi-valor">${ativos.length} <small>de ${monitorados.length}</small></div>
        <div class="kpi-rodape">${contagem.atencao} confirmados · ${contagem.observar} novos</div>
      </div>
      <div class="card destaque">
        <h3>Direção do erro</h3>
        <div class="kpi-valor">${Math.abs(vies) <= 0.05 ? "Equilibrada" : vies > 0 ? "Acima" : "Abaixo"}</div>
        <div class="kpi-rodape">${Math.abs(vies) <= 0.05 ? "a previsão não erra mais para um lado" : `a previsão está ${pct(Math.abs(vies), 0)} ${vies > 0 ? "acima" : "abaixo"} do realizado`}</div>
      </div>
    </div>

    <div class="grade g2-1 secao entra">
      <section class="card">
        <h3>O que fazer agora</h3>
        <ol class="acoes">${acoes.map((a, i) => `<li class="acao ${a.nivel}"><span class="acao-n">${i + 1}</span><div><b>${a.titulo}</b><p>${a.texto}</p>
          ${a.terminais ? `<div class="chips">${a.terminais.map((t) => `<a class="chip em-alerta" href="#/terminal/${t}">${t} →</a>`).join("")}</div>` : ""}</div></li>`).join("")}</ol>
      </section>
      <section class="card flex">
        <h3>Acerto mês a mês</h3>
        <p class="ajuda">Quanto maior, mais confiável a previsão.</p>
        <div class="grafico" id="g-mensal"></div>
      </section>
    </div>

    <section class="card secao entra">
      <div class="card-topo"><div><h3>Situação dos terminais</h3><p class="ajuda">Cor: situação atual. Número: acerto histórico da previsão. Clique para ver o terminal.</p></div>
        <div class="legenda"><span><i class="caixa" style="background:var(--alerta)"></i>Atenção (${contagem.atencao})</span><span><i class="caixa" style="background:#f2a600"></i>Observar (${contagem.observar})</span><span><i class="caixa" style="background:var(--ok)"></i>Normal (${contagem.ok})</span><span data-dica="Menos de ${par.min_pares_recente} previsões puderam ser comparadas com o realizado nas últimas duas semanas, em geral porque o terminal teve poucos dias previstos no período. Com tão pouco, não dá para dizer se a previsão piorou."><i class="caixa" style="background:var(--painel)"></i>Sem avaliação recente (${contagem.semleitura})</span></div></div>
      <div class="ladrilhos">${tiles.map((t) => `<a class="ladrilho ${t.sit}" href="#/terminal/${t.terminal}">
          <span class="lad-nome">${t.terminal}</span>
          <span class="lad-valor">${pctAcerto(t.wape)}</span>
          <span class="lad-rot">${ROT_SIT[t.sit]}</span></a>`).join("")}</div>
    </section>`;

  // medidor (semicírculo)
  grafico($("#g-medidor"), {
    tooltip: false,
    series: [{
      type: "gauge", startAngle: 200, endAngle: -20, min: 0, max: 100, radius: "100%", center: ["50%", "62%"],
      progress: { show: true, width: 16, roundCap: true, itemStyle: { color: acAtual >= 0.75 ? COR.ok : acAtual >= 0.6 ? "#f2a600" : COR.alerta } },
      axisLine: { lineStyle: { width: 16, color: [[1, "rgba(255,255,255,.35)"]] }, roundCap: true },
      pointer: { show: false }, axisTick: { show: false }, splitLine: { show: false }, axisLabel: { show: false },
      anchor: { show: false }, title: { show: false },
      detail: { valueAnimation: true, offsetCenter: [0, "-6%"], fontSize: 44, fontWeight: 800, color: COR.marinho, formatter: (v) => `${Math.round(v)}%` },
      data: [{ value: Math.round(acAtual * 100) }],
    }],
  });

  grafico($("#g-mensal"), {
    tooltip: { trigger: "axis", axisPointer: { type: "shadow" }, formatter: (ps) => { const p = mensal[ps[0].dataIndex]; return `<b>${mesAno(p.mes)}</b><br>Acerto ${pctAcerto(p.wape)}<br>${num(p.n)} previsões`; } },
    grid: { left: 8, right: 8, top: 28, bottom: 8, containLabel: true },
    xAxis: eixoCat(mensal.map((m) => mesAno(m.mes))),
    yAxis: eixoVal({ min: 0, max: 1, splitNumber: 4 }),
    series: [{
      type: "bar", barWidth: "56%",
      data: mensal.map((m) => ({ value: acerto(m.wape), itemStyle: { color: acerto(m.wape) < 0.65 ? COR.alerta : COR.serie, borderRadius: [5, 5, 0, 0] } })),
      label: { show: true, position: "top", color: COR.marinho, fontWeight: 700, fontSize: 12, formatter: (p) => pct(p.value, 0) },
    }],
  });
}

function graficoHorizonte(el, linhas) {
  grafico(el, {
    tooltip: { trigger: "axis", axisPointer: { type: "shadow" }, formatter: (ps) => { const p = linhas[ps[0].dataIndex]; return `<b>D${p.horizonte}</b><br>Erro ${pct(p.wape)}<br>${num(p.n)} previsões`; } },
    xAxis: eixoCat(linhas.map((h) => "D" + h.horizonte)),
    yAxis: eixoVal({ min: 0 }),
    series: [{
      type: "bar", data: linhas.map((h) => h.wape), barWidth: "44%",
      itemStyle: { color: COR.serie, borderRadius: [4, 4, 0, 0] },
      label: { show: true, position: "top", color: COR.marinho, fontSize: 11, fontWeight: 700, formatter: (p) => pct(p.value, 0) },
    }],
  });
}

async function telaTerminal(terminal) {
  const terminais = await api("/terminais");
  if (!terminal || !terminais.some((t) => t.terminal === terminal)) {
    const padrao = terminais.find((t) => t.em_alerta) || terminais.find((t) => t.amostra_suficiente) || terminais[0];
    history.replaceState(null, "", `#/terminal/${padrao.terminal}`);
    terminal = padrao.terminal;
  }
  const [det, serie, alertas] = await Promise.all([
    api(`/terminais/${terminal}`), api(`/terminais/${terminal}/serie`), api("/alertas"),
  ]);
  const resumo = terminais.find((t) => t.terminal === terminal);
  const cob = det.cobertura || {};
  const acc = det.acuracia || {};
  const al = det.alerta;
  const ultimo = serie.at(-1) || {};
  const grupos = [
    ["Em alerta", terminais.filter((t) => t.em_alerta)],
    ["Monitorados", terminais.filter((t) => !t.em_alerta && t.amostra_suficiente)],
    ["Poucos dados", terminais.filter((t) => !t.amostra_suficiente)],
  ];

  const acHoje = (ultimo.n_recente || 0) >= 30 ? acerto(ultimo.wape_recente) : null;
  const acAntes = acerto(ultimo.wape_base);
  const viesR = ultimo.vies_pct_recente;
  const direcao = viesR == null ? "" : viesR > 0.05 ? `A previsão está ${pct(viesR, 0)} acima do realizado.` : viesR < -0.05 ? `A previsão está ${pct(-viesR, 0)} abaixo do realizado.` : "A previsão não erra mais para um lado.";
  let titulo; let texto;
  if (al) {
    titulo = `${terminal} precisa de atenção`;
    texto = `Desde ${data(al.em_alerta_desde)} a previsão acerta ${pct(acerto(al.wape_recente), 0)}, contra ${pct(acerto(al.wape_base), 0)} antes. ${direcao}`;
  } else if (!resumo.amostra_suficiente) {
    titulo = `${terminal} ainda tem poucos dados`;
    texto = `Só ${num(acc.n || 0)} previsões puderam ser comparadas com o realizado. É cedo para dizer se a previsão é confiável.`;
  } else {
    titulo = `${terminal} está dentro do padrão`;
    texto = acHoje == null ? "Poucas previsões avaliadas nas últimas duas semanas." : `A previsão acerta ${pct(acHoje, 0)} nas últimas duas semanas, perto dos ${pct(acAntes, 0)} de antes. ${direcao}`;
  }

  conteudo.innerHTML = `
    <div class="barra-ctrl entra">
      <label class="busca">
        <select id="sel-terminal" aria-label="Terminal">
          ${grupos.filter(([, l]) => l.length).map(([g, l]) => `<optgroup label="${g}">${l.map((t) => `<option value="${t.terminal}" ${t.terminal === terminal ? "selected" : ""}>${t.terminal}</option>`).join("")}</optgroup>`).join("")}
        </select></label>
      <div class="chips">${terminais.filter((t) => t.em_alerta).map((t) => `<a class="chip em-alerta ${t.terminal === terminal ? "ativo" : ""}" href="#/terminal/${t.terminal}">${t.terminal}</a>`).join("")}</div>
    </div>
    ${faixa({ titulo, texto, num: acHoje == null ? "—" : pct(acHoje, 0), rotulo: "acerto últimos 14 dias" })}
    <div class="grade g4 secao entra">
      ${kpi({ rotulo: "Acerto últimos 14 dias", valor: acHoje == null ? "—" : pct(acHoje, 0), rodape: acHoje == null || acAntes == null ? "" : `${acHoje - acAntes < -0.02 ? `<span class="delta pior">▼ ${num((acAntes - acHoje) * 100)} pontos</span>` : acHoje - acAntes > 0.02 ? `<span class="delta melhor">▲ ${num((acHoje - acAntes) * 100)} pontos</span>` : '<span class="delta neutro">estável</span>'} vs ${pct(acAntes, 0)} antes`, ajuda: "Acerto = 100% menos o erro percentual (WAPE)." })}
      ${kpi({ rotulo: "Acerto histórico", valor: pctAcerto(acc.wape), rodape: `desde ${data(serie[0]?.date)}` })}
      ${kpi({ rotulo: "Direção do erro", valor: viesR == null ? "—" : Math.abs(viesR) <= 0.05 ? "Equilibrada" : viesR > 0 ? "Acima" : "Abaixo", rodape: viesR == null || Math.abs(viesR) <= 0.05 ? "últimos 14 dias" : `previsão ${pct(Math.abs(viesR), 0)} ${viesR > 0 ? "acima" : "abaixo"} do realizado` })}
      ${kpi({ rotulo: al ? "Em alerta há" : "Alertas no período", valor: al ? `${al.dias} <small>${al.dias > 1 ? "dias" : "dia"}</small>` : num(det.episodios.length), rodape: al ? `desde ${data(al.em_alerta_desde)}` : "vezes em que a previsão piorou" })}
    </div>
    <div class="grade g2-1 secao entra">
      <div class="card">
        <div class="card-topo"><div><h3>Previsão × realizado</h3><p class="ajuda">O que foi previsto para cada dia e o que aconteceu. Arraste a barra para mudar o período.</p></div>
          <div class="segmentado" id="seg-h" title="Antecedência da previsão">${[0, 1, 2, 3, 4, 5, 6, 7].map((h) => `<button data-h="${h}" class="${h === 1 ? "ativo" : ""}">${h === 0 ? "No dia" : h === 1 ? "1 dia antes" : h + "d"}</button>`).join("")}</div></div>
        <div class="legenda" style="margin-top:10px"><span><i style="background:${COR.serie}"></i>Previsto</span><span><i style="background:${COR.realizado}"></i>Realizado</span><span><i class="caixa" style="background:rgba(244,114,48,.18)"></i>Período em alerta</span></div>
        <div class="grafico alto" id="g-pr"></div>
      </div>
      <div class="card"><h3>Histórico de alertas</h3>
        ${det.episodios.length ? `<ul class="linha-tempo">${det.episodios.slice(0, 8).map((e) => `<li class="${e.fim === DADOS_ATE ? "atual" : ""}">
          <b>${data(e.inicio)} → ${e.fim === DADOS_ATE ? "hoje" : data(e.fim)}</b><small>${e.dias} ${e.dias > 1 ? "dias" : "dia"} · acerto chegou a ${pctAcerto(e.pior_wape_recente)}</small></li>`).join("")}</ul>`
          : '<p class="ajuda" style="margin-top:14px">Nunca entrou em alerta.</p>'}
      </div>
    </div>
    <details class="tecnico secao entra">
      <summary>Detalhe técnico <span>erro por horizonte, regra do alerta e cobertura dos dados</span></summary>
      <div class="subfaixa" style="margin-top:16px"><span><b>${num(cob.validos)}</b> previsões avaliadas</span><span><b>${num(cob.sem_previsao)}</b> sem previsão</span>
        <span><b>${num(cob.sem_realizado)}</b> sem realizado</span>${cob.realizado_negativo ? `<span><b>${num(cob.realizado_negativo)}</b> realizados negativos fora da conta</span>` : ""}<span>erro médio (MAE) <b>${num(acc.mae, 2)}</b></span></div>
      <div class="grade g2-1" style="margin-top:20px">
        <div class="card">
          <h3>Regra do alerta: erro (WAPE) ${info(`Alerta quando o erro dos últimos ${alertas.parametros.janela_recente_dias} dias passa de ${num(alertas.parametros.fator_piora, 1)}× o erro dos ${alertas.parametros.janela_base_dias} dias anteriores e também fica ${num(alertas.parametros.piora_minima_pp * 100)} p.p. acima, com pelo menos ${alertas.parametros.min_pares_recente} previsões na janela.`)}</h3>
          <div class="legenda" style="margin-top:10px"><span><i style="background:${COR.serie}"></i>Erro 14 dias</span><span><i style="background:${COR.referencia}"></i>Erro 60 dias anteriores</span><span><i style="background:${COR.alerta}"></i>Limite do alerta</span></div>
          <div class="grafico" id="g-regra"></div>
        </div>
        <div class="card"><h3>Erro (WAPE) por horizonte</h3><p class="ajuda">D0 é o próprio dia; D7, sete dias antes.</p><div class="grafico" id="g-th"></div></div>
      </div>
    </details>`;

  $("#sel-terminal").addEventListener("change", (e) => { location.hash = `#/terminal/${e.target.value}`; });
  const faixas = faixasAlerta(serie);

  const gPr = grafico($("#g-pr"), {});
  async function desenharPR(h) {
    const pontos = await api(`/terminais/${terminal}/previsto-realizado?horizonte=${h}`);
    const ini = pontos.length ? somaDias(pontos.at(-1).date, -90) : null;
    gPr.setOption({
      tooltip: { ...tooltipBase, trigger: "axis", formatter: (ps) => { const p = pontos[ps[0].dataIndex]; const erro = p.previsto != null && p.realizado != null ? p.previsto - p.realizado : null;
        return `<b>${data(p.date)}</b> · D${h}<br>Previsto ${num(p.previsto, 2)}<br>Realizado ${num(p.realizado, 2)}${erro != null ? `<br>Diferença ${erro > 0 ? "+" : ""}${num(erro, 2)}` : ""}`; } },
      grid: { left: 8, right: 16, top: 16, bottom: 56, containLabel: true },
      xAxis: eixoData(), yAxis: { type: "value", splitLine: { lineStyle: { color: COR.grade } }, axisLabel: { color: COR.eixo, fontSize: 11.5 } },
      dataZoom: [{ type: "inside", startValue: ini }, { type: "slider", startValue: ini, height: 22, bottom: 8, borderColor: COR.grade, fillerColor: "rgba(86,164,224,.15)",
        handleStyle: { color: COR.azulClaro, borderColor: COR.azulClaro }, moveHandleStyle: { color: COR.azulClaro }, dataBackground: { lineStyle: { color: COR.painel }, areaStyle: { color: "#eef2f6" } },
        textStyle: { color: COR.eixo, fontSize: 10 }, labelFormatter: (v) => data(new Date(v).toISOString().slice(0, 10)) }],
      series: [
        { name: "Realizado", type: "line", data: pontos.map((p) => [p.date, p.status === "realizado_negativo" ? null : p.realizado]), showSymbol: false, connectNulls: false,
          lineStyle: { color: COR.realizado, width: 1.8 }, areaStyle: { color: "rgba(91,111,132,.08)" }, markArea: sombraAlerta(faixas) },
        { name: "Previsto", type: "line", data: pontos.map((p) => [p.date, p.previsto]), showSymbol: false, lineStyle: { color: COR.serie, width: 2.2 } },
      ],
    }, { replaceMerge: ["series"] });
  }
  desenharPR(1);
  $("#seg-h").addEventListener("click", (e) => {
    const b = e.target.closest("button"); if (!b) return;
    $("#seg-h").querySelectorAll("button").forEach((x) => x.classList.toggle("ativo", x === b));
    desenharPR(Number(b.dataset.h));
  });

  const porH = det.por_horizonte;
  if (porH.length) graficoHorizonte($("#g-th"), porH);

  const par = alertas.parametros;
  $("details.tecnico").addEventListener("toggle", () => graficos.forEach((g) => g.resize()));
  grafico($("#g-regra"), {
    tooltip: { trigger: "axis", formatter: (ps) => { const p = serie[ps[0].dataIndex]; return `<b>${data(p.date)}</b><br>Erro 14 dias ${pct(p.wape_recente)}<br>Erro 60 dias anteriores ${pct(p.wape_base)}${p.em_alerta ? '<br><b style="color:#ffb38d">em alerta</b>' : ""}`; } },
    grid: { left: 8, right: 16, top: 16, bottom: 8, containLabel: true },
    xAxis: eixoData(), yAxis: eixoVal({ min: 0 }),
    series: [
      { type: "line", data: serie.map((p) => [p.date, p.wape_base]), showSymbol: false, lineStyle: { color: COR.referencia, width: 1.8, type: "dashed" } },
      { type: "line", data: serie.map((p) => [p.date, p.wape_base == null ? null : Math.max(p.wape_base * par.fator_piora, p.wape_base + par.piora_minima_pp)]), showSymbol: false, lineStyle: { color: COR.alerta, width: 1.2, type: "dotted" } },
      { type: "line", data: serie.map((p) => [p.date, p.wape_recente]), showSymbol: false, lineStyle: { color: COR.serie, width: 2.4 }, markArea: sombraAlerta(faixas) },
    ],
  });
}

const COLUNAS_COMPARAR = [
  { chave: "terminal", rotulo: "Terminal" },
  { chave: "situacao", rotulo: "Situação" },
  { chave: "acerto_recente", rotulo: "Acerto 14 dias", num: true },
  { chave: "variacao", rotulo: "Variação", num: true },
  { chave: "acerto", rotulo: "Acerto histórico", num: true },
  { chave: "vies_pct", rotulo: "Direção do erro", num: true },
  { chave: "n", rotulo: "Previsões", num: true },
];
let ordemComparar = { chave: "acerto_recente", desc: false };

async function telaComparar() {
  const [terminais, matriz] = await Promise.all([api("/terminais"), api("/acuracia/terminal-horizonte")]);
  const linhas = terminais.map((t) => ({
    ...t, situacao: t.em_alerta ? 0 : t.amostra_suficiente ? 1 : 2,
    recente_ok: t.wape_recente != null && (t.n_recente || 0) >= 30,
    acerto: acerto(t.wape),
    acerto_recente: t.wape_recente != null && (t.n_recente || 0) >= 30 ? acerto(t.wape_recente) : null,
    variacao: t.wape_recente != null && t.wape_base != null && (t.n_recente || 0) >= 30 ? acerto(t.wape_recente) - acerto(t.wape_base) : null,
  }));
  const suficientes = linhas.filter((l) => l.amostra_suficiente).sort((a, b) => b.wape - a.wape).map((l) => l.terminal);

  conteudo.innerHTML = `
    <div class="secao-titulo entra" style="margin-top:0"><h2 style="font-size:26px">Ranking dos terminais</h2><span>do menor para o maior acerto recente · clique para ver o terminal</span></div>
    <div class="card entra">
      <div class="card-topo"><div><h3>Todos os terminais</h3><p class="ajuda">Acerto = 100% menos o erro percentual. Terminais com poucas previsões avaliadas ficam no fim, em cinza.</p></div></div>
      <div class="tabela-wrap"><table id="tab-comparar"><thead></thead><tbody></tbody></table></div>
    </div>
    <details class="tecnico secao entra">
      <summary>Detalhe técnico <span>erro (WAPE) por terminal e horizonte</span></summary>
      <div class="card" style="margin-top:16px">
        <h3>Erro por terminal e horizonte</h3><p class="ajuda">Quanto mais escuro, maior o erro. Ordenado do terminal que mais erra para o que menos erra.</p>
        <div class="grafico" id="g-calor" style="height:${Math.max(320, suficientes.length * 26 + 70)}px"></div>
      </div>
    </details>`;
  $("details.tecnico").addEventListener("toggle", () => graficos.forEach((g) => g.resize()));

  function desenharTabela() {
    const { chave, desc } = ordemComparar;
    const ordenadas = [...linhas].sort((a, b) => {
      if (a.amostra_suficiente !== b.amostra_suficiente) return a.amostra_suficiente ? -1 : 1;
      const va = a[chave]; const vb = b[chave];
      if (va == null) return 1; if (vb == null) return -1;
      const r = typeof va === "string" ? va.localeCompare(vb) : va - vb;
      return desc ? -r : r;
    });
    $("#tab-comparar thead").innerHTML = `<tr>${COLUNAS_COMPARAR.map((c) => `<th class="ord ${c.num ? "num" : ""}" data-chave="${c.chave}">${c.rotulo}${c.chave === chave ? `<span class="seta-ord">${desc ? "↓" : "↑"}</span>` : ""}</th>`).join("")}</tr>`;
    $("#tab-comparar tbody").innerHTML = ordenadas.map((t) => `
      <tr class="link ${t.amostra_suficiente ? "" : "fraco"}" data-terminal="${t.terminal}">
        <td class="forte">${t.terminal}</td><td>${seloTerminal(t)}</td>
        <td class="num">${t.recente_ok ? `<div class="barrinha ${t.em_alerta ? "alerta" : ""}"><span class="forte">${pct(t.acerto_recente, 0)}</span><i style="width:${Math.round(t.acerto_recente * 90)}px"></i></div>` : `<span style="color:var(--texto-3)" data-dica="Menos de 30 previsões comparadas com o realizado nos últimos 14 dias">sem avaliação recente</span>`}</td>
        <td class="num">${t.variacao == null ? "—" : `<span class="delta ${Math.abs(t.variacao) < 0.02 ? "neutro" : t.variacao < 0 ? "pior" : "melhor"}">${t.variacao < 0 ? "▼" : t.variacao > 0 ? "▲" : ""} ${num(Math.abs(t.variacao) * 100)} pts</span>`}</td>
        <td class="num">${pct(t.acerto, 0)}</td>
        <td class="num">${t.vies_pct == null ? "—" : Math.abs(t.vies_pct) <= 0.05 ? '<span style="color:var(--texto-3)">equilibrada</span>' : `${t.vies_pct > 0 ? "acima" : "abaixo"} <span style="color:var(--texto-3)">${pct(Math.abs(t.vies_pct), 0)}</span>`}</td>
        <td class="num">${num(t.n)}</td>
      </tr>`).join("");
  }
  desenharTabela();
  $("#tab-comparar thead").addEventListener("click", (e) => {
    const th = e.target.closest("th"); if (!th) return;
    const chave = th.dataset.chave;
    ordemComparar = { chave, desc: ordemComparar.chave === chave ? !ordemComparar.desc : chave === "n" };
    desenharTabela();
  });
  $("#tab-comparar tbody").addEventListener("click", (e) => {
    const tr = e.target.closest("tr[data-terminal]"); if (tr) location.hash = `#/terminal/${tr.dataset.terminal}`;
  });

  const celulas = matriz.filter((c) => suficientes.includes(c.terminal) && c.wape != null)
    .map((c) => [c.horizonte, suficientes.indexOf(c.terminal), c.wape, c.n]);
  const teto = Math.min(0.6, Math.max(...celulas.map((c) => c[2])));
  const g = grafico($("#g-calor"), {
    tooltip: { formatter: (p) => `<b>${suficientes[p.value[1]]} · D${p.value[0]}</b><br>Erro ${pct(p.value[2])}<br>${num(p.value[3])} previsões` },
    grid: { left: 8, right: 96, top: 8, bottom: 8, containLabel: true },
    xAxis: eixoCat([0, 1, 2, 3, 4, 5, 6, 7].map((h) => "D" + h), { position: "top" }),
    yAxis: eixoCat(suficientes, { inverse: true, axisLabel: { color: COR.marinho, fontWeight: 700, fontSize: 12 } }),
    visualMap: { dimension: 2, min: 0, max: teto, calculable: false, orient: "vertical", right: 0, top: "middle", inRange: { color: SEQ },
      text: ["mais erro", "menos erro"], textStyle: { color: COR.eixo, fontSize: 11 }, itemHeight: 160, formatter: (v) => pct(v, 0) },
    series: [{
      type: "heatmap", itemStyle: { borderColor: "#fff", borderWidth: 2, borderRadius: 4 },
      // texto escuro em célula clara e branco em célula escura, para ler sempre
      data: celulas.map((c) => ({ value: c, label: { color: c[2] > teto * 0.5 ? "#fff" : COR.marinho } })),
      label: { show: true, fontSize: 10.5, fontWeight: 600, formatter: (p) => pct(p.value[2], 0) },
      emphasis: { itemStyle: { borderColor: COR.marinho, borderWidth: 2 } },
    }],
  });
  g.on("click", (p) => { location.hash = `#/terminal/${suficientes[p.value[1]]}`; });
}

const NOMES_FATOR = {
  mes: "Mês", avg_idle_time_hours: "Ociosidade do terminal", previsto: "Volume previsto", unload_count: "Descargas previstas",
  fila_sum: "Navios na fila", saldo_fiscal_ponderado_descarga: "Saldo fiscal de descarga", max_tempo_fila: "Tempo máximo de fila",
  horas: "Horas de operação previstas", indice_descarga_d_1: "Índice de descarga (dia anterior)", dia_semana: "Dia da semana",
  carregando_sum: "Navios carregando", indice_descarga_d1: "Índice de descarga (dia seguinte)", horizonte: "Horizonte",
  fim_de_semana: "Fim de semana", reprocessado: "Previsão reprocessada", chuva_d0: "Chuva no dia", chuva_d_1: "Chuva no dia anterior", chuva_d1: "Chuva no dia seguinte",
};
const DIAS = { Monday: "segunda", Tuesday: "terça", Wednesday: "quarta", Thursday: "quinta", Friday: "sexta", Saturday: "sábado", Sunday: "domingo" };
const nomeFaixa = (f) => DIAS[f] || String(f ?? "sem dado").replace(/\./g, ",");

let filtrosBase = { versao: "consolidada", terminal: "", horizonte: "", data_inicio: "", data_fim: "", offset: 0 };
const LIMITE_BASE = 50;

async function telaDados() {
  const [qualidade, analise, terminais] = await Promise.all([api("/qualidade"), api("/analise/fatores"), api("/terminais")]);
  const chec = qualidade.checagens;
  const bloq = chec.filter((c) => c.nivel === "bloqueia");
  const falhas = bloq.filter((c) => c.violacoes > 0);
  const avisos = chec.filter((c) => c.nivel === "avisa" && c.violacoes > 0);
  const fatores = analise.amplitude.filter((a) => a.amplitude != null);

  conteudo.innerHTML = `
    <div class="secao-titulo entra" style="margin-top:0"><h2 style="font-size:26px">Dados e qualidade</h2><span>dados até ${data(DADOS_ATE)}</span></div>
    <div class="grade g3 entra">
      <div class="card">
        <div class="status-grande"><div class="status-icone ${falhas.length ? "falha" : "ok"}">${falhas.length ? "!" : "✓"}</div>
          <div><h2>${falhas.length ? `${falhas.length} checagens bloquearam a carga` : "Última carga aprovada"}</h2>
          <p>${bloq.length - falhas.length} de ${bloq.length} checagens bloqueantes ok · ${avisos.length} ${avisos.length === 1 ? "aviso" : "avisos"}</p></div></div>
        <ul class="lista">${[...falhas, ...avisos].map((c) => `<li><span>${esc(c.nome)}<small>${c.nivel === "bloqueia" ? "bloqueia a carga" : "aviso, não bloqueia"}</small></span><span class="n">${num(c.violacoes)}</span></li>`).join("")}
          <li><span>Demais checagens<small>chaves únicas, conflitos, horizontes, fuso, partições</small></span><span class="selo ok">ok</span></li></ul>
      </div>
      <div class="card" style="grid-column: span 2">
        <h3>Consistência entre fontes</h3>
        <ul class="lista">${qualidade.consistencia.map((c) => `<li><span>${esc(c.item)}<small>${esc(c.leitura)}</small></span><span class="n">${num(c.valor)}</span></li>`).join("")}</ul>
      </div>
    </div>

    <div class="grade g2-1 secao entra">
      <div class="card">
        <h3>O que mais muda o erro ${info("Diferença de erro entre a melhor e a pior faixa de cada fator. Fatores conhecidos antes da previsão podem entrar no modelo; os conhecidos só depois ajudam a explicar o erro.")}</h3>
        <div class="legenda" style="margin-top:10px"><span><i class="caixa" style="background:${COR.serie}"></i>Conhecido antes da previsão</span><span><i class="caixa" style="background:${COR.aqua}"></i>Só depois do dia</span></div>
        <div class="grafico" id="g-fatores" style="height:${fatores.length * 30 + 40}px"></div>
      </div>
      <div class="card">
        <div class="card-topo"><h3>Faixas do fator</h3></div>
        <label class="busca" style="display:block;margin-top:12px"><select id="sel-fator" style="width:100%">${fatores.map((f) => `<option value="${f.fator}">${NOMES_FATOR[f.fator] || f.fator}</option>`).join("")}</select></label>
        <div class="tabela-wrap" style="margin-top:14px"><table><thead><tr><th>Faixa</th><th class="num">Erro</th><th class="num">Tendência</th><th class="num">Previsões</th></tr></thead><tbody id="tab-faixas"></tbody></table></div>
      </div>
    </div>

    <div class="card secao entra">
      <div class="card-topo"><div><h3>Explorar a base</h3><p class="ajuda">Consolidada: só a versão vigente de cada previsão. Todas as versões: inclui as reprocessadas.</p></div>
        <button class="botao sec" id="baixar">Baixar página (CSV)</button></div>
      <div class="barra-ctrl" style="margin:16px 0 0">
        <div class="segmentado" id="seg-versao"><button data-v="consolidada">Consolidada</button><button data-v="reconstruida">Todas as versões</button></div>
        <label class="busca"><select id="f-terminal" aria-label="Terminal"><option value="">Todos os terminais</option>${terminais.map((t) => `<option>${t.terminal}</option>`).join("")}</select></label>
        <label class="busca"><select id="f-horizonte" aria-label="Horizonte"><option value="">Todos os horizontes</option>${[0, 1, 2, 3, 4, 5, 6, 7].map((h) => `<option value="${h}">D${h}</option>`).join("")}</select></label>
        <input class="campo" type="date" id="f-ini" aria-label="De"><input class="campo" type="date" id="f-fim" aria-label="Até">
      </div>
      <div class="tabela-wrap" style="max-height:520px;margin-top:16px"><table class="base-tabela" id="tab-base"></table></div>
      <div class="barra-ctrl" style="margin:16px 0 0;justify-content:space-between"><span class="ajuda" id="base-info"></span>
        <span><button class="botao sec" id="pg-ant">← Anterior</button> <button class="botao sec" id="pg-prox">Próxima →</button></span></div>
    </div>`;

  const cores = fatores.map((f) => (f.conhecido === "antes" ? COR.serie : COR.aqua));
  const gF = grafico($("#g-fatores"), {
    tooltip: { trigger: "axis", axisPointer: { type: "shadow" }, formatter: (ps) => { const f = fatores[ps[0].dataIndex];
      return `<b>${NOMES_FATOR[f.fator] || f.fator}</b><br>Melhor faixa: ${esc(nomeFaixa(f.faixa_melhor))} (${pct(f.menor_wape, 0)})<br>Pior faixa: ${esc(nomeFaixa(f.faixa_pior))} (${pct(f.maior_wape, 0)})`; } },
    grid: { left: 8, right: 48, top: 4, bottom: 4, containLabel: true },
    xAxis: { type: "value", show: false },
    yAxis: eixoCat(fatores.map((f) => NOMES_FATOR[f.fator] || f.fator), { inverse: true, axisLine: { show: false }, axisLabel: { color: COR.marinho, fontSize: 12 } }),
    series: [{ type: "bar", barWidth: 14, data: fatores.map((f, i) => ({ value: f.amplitude, itemStyle: { color: cores[i], borderRadius: [0, 4, 4, 0] } })),
      label: { show: true, position: "right", color: COR.marinho, fontSize: 11.5, fontWeight: 700, formatter: (p) => num(p.value * 100) + " p.p." } }],
  });
  function desenharFaixas(fator) {
    const fx = analise.faixas.filter((f) => f.fator === fator);
    $("#tab-faixas").innerHTML = fx.map((f) => `<tr><td>${esc(nomeFaixa(f.faixa))}</td><td class="num forte">${pct(f.wape)}</td><td class="num">${sinal(f.vies_pct, 0)}</td><td class="num">${num(f.n)}</td></tr>`).join("");
  }
  desenharFaixas(fatores[0]?.fator);
  $("#sel-fator").addEventListener("change", (e) => desenharFaixas(e.target.value));
  gF.on("click", (p) => { const f = fatores[p.dataIndex]; $("#sel-fator").value = f.fator; desenharFaixas(f.fator); });

  // explorador da base
  const f = filtrosBase;
  $("#f-terminal").value = f.terminal; $("#f-horizonte").value = f.horizonte; $("#f-ini").value = f.data_inicio; $("#f-fim").value = f.data_fim;
  let paginaAtual = null;
  async function carregarBase() {
    $("#seg-versao").querySelectorAll("button").forEach((b) => b.classList.toggle("ativo", b.dataset.v === f.versao));
    const q = new URLSearchParams({ versao: f.versao, limite: LIMITE_BASE, offset: f.offset });
    ["terminal", "horizonte", "data_inicio", "data_fim"].forEach((k) => { if (f[k] !== "") q.set(k, f[k]); });
    $("#tab-base").style.opacity = .5;
    try {
      paginaAtual = await api("/base?" + q.toString());
    } catch (e) {
      $("#base-info").textContent = e.message; $("#tab-base").style.opacity = 1; return;
    }
    const linhas = paginaAtual.linhas;
    const cols = linhas.length ? Object.keys(linhas[0]) : [];
    $("#tab-base").innerHTML = linhas.length
      ? `<thead><tr>${cols.map((c) => `<th>${esc(c)}</th>`).join("")}</tr></thead><tbody>${linhas.map((l) => `<tr>${cols.map((c) => {
          const v = l[c];
          if (typeof v === "number") return `<td class="num">${Number.isInteger(v) ? num(v) : num(v, 2)}</td>`;
          if (c === "date" || c === "data_previsao") return `<td>${data(v)}</td>`;
          return `<td>${esc(v ?? "—")}</td>`;
        }).join("")}</tr>`).join("")}</tbody>`
      : '<tbody><tr><td class="vazio">Nenhuma linha com esses filtros.</td></tr></tbody>';
    $("#tab-base").style.opacity = 1;
    const ate = Math.min(paginaAtual.offset + LIMITE_BASE, paginaAtual.total);
    $("#base-info").textContent = paginaAtual.total ? `${num(paginaAtual.offset + 1)}–${num(ate)} de ${num(paginaAtual.total)} linhas` : "";
    $("#pg-ant").disabled = paginaAtual.offset === 0;
    $("#pg-prox").disabled = ate >= paginaAtual.total;
  }
  const mudar = (k, v) => { f[k] = v; f.offset = 0; carregarBase(); };
  $("#seg-versao").addEventListener("click", (e) => { const b = e.target.closest("button"); if (b) mudar("versao", b.dataset.v); });
  $("#f-terminal").addEventListener("change", (e) => mudar("terminal", e.target.value));
  $("#f-horizonte").addEventListener("change", (e) => mudar("horizonte", e.target.value));
  $("#f-ini").addEventListener("change", (e) => mudar("data_inicio", e.target.value));
  $("#f-fim").addEventListener("change", (e) => mudar("data_fim", e.target.value));
  $("#pg-ant").addEventListener("click", () => { f.offset = Math.max(0, f.offset - LIMITE_BASE); carregarBase(); });
  $("#pg-prox").addEventListener("click", () => { f.offset += LIMITE_BASE; carregarBase(); });
  $("#baixar").addEventListener("click", () => {
    if (!paginaAtual || !paginaAtual.linhas.length) return;
    const cols = Object.keys(paginaAtual.linhas[0]);
    const csv = [cols.join(","), ...paginaAtual.linhas.map((l) => cols.map((c) => { const v = l[c] ?? ""; return /[",\n]/.test(String(v)) ? `"${String(v).replace(/"/g, '""')}"` : v; }).join(","))].join("\n");
    const a = document.createElement("a");
    a.href = URL.createObjectURL(new Blob([csv], { type: "text/csv;charset=utf-8" }));
    a.download = `base_${f.versao}_${f.offset / LIMITE_BASE + 1}.csv`; a.click(); URL.revokeObjectURL(a.href);
  });
  carregarBase();
}

/* ---------------- roteamento ---------------- */
const TELAS = { painel: telaPainel, terminal: telaTerminal, comparar: telaComparar, dados: telaDados };
const TITULOS = { painel: "Visão geral", terminal: "Terminais", comparar: "Ranking", dados: "Qualidade dos dados" };

async function rotear() {
  const [, tela = "painel", arg] = (location.hash || "#/painel").split("/");
  const nome = TELAS[tela] ? tela : "painel";
  document.querySelectorAll(".menu a").forEach((a) => a.classList.toggle("ativo", a.dataset.tela === nome));
  graficos.forEach((g) => g.dispose()); graficos = [];
  dica.hidden = true;
  conteudo.innerHTML = '<div class="carregando"><span></span></div>';
  try {
    if (!DADOS_ATE) {
      const saude = await api("/saude");
      DADOS_ATE = saude.ultima_data;
      $("#data-ref").textContent = `Dados até ${data(DADOS_ATE)}`;
    }
    await TELAS[nome](arg && decodeURIComponent(arg));
    document.title = `${nome === "terminal" && arg ? decodeURIComponent(arg) : TITULOS[nome]} · Monitor de Produtividade`;
  } catch (e) {
    console.error(e);
    conteudo.innerHTML = `<div class="erro"><b>Não foi possível carregar os dados.</b><br>${esc(e.message)}</div>`;
    $("#data-ref").textContent = "sem conexão"; $("#data-ref").classList.add("falha");
  }
  window.scrollTo({ top: 0 });
}
window.addEventListener("hashchange", rotear);
rotear();
