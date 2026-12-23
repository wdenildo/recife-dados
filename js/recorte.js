/**
 * O que os gráficos por grupo, por RPA e por bairro mostram em cada recorte.
 *
 * Regra: todo gráfico usa o resumo do recorte completo, com todos os filtros
 * aplicados. Quando o filtro é do próprio gráfico (grupo no gráfico de grupos,
 * RPA ou bairro no de RPAs, bairro no de bairros), aparecem só os itens
 * escolhidos, com os números do recorte; item escolhido sem chamado no recorte
 * aparece com zero, para continuar clicável (clicar nele desfaz o filtro).
 *
 * As leituras abaixo dos gráficos saem como lista de trechos: texto simples ou
 * { forte: 'texto' } para o que vai em destaque. Quem desenha decide a tag.
 *
 * Não mexe em DOM; roda igual no navegador e no Node.
 */

import { percentual } from './dados.js';
import { formatarInteiro, formatarPercentual } from './formato.js';

export const MINIMO_PARA_COMPARAR = 100;

function conferirResumo(resumo, campo) {
  if (resumo === null || typeof resumo !== 'object' || !Array.isArray(resumo[campo])) {
    throw new TypeError(`resumo inválido: esperava o retorno de resumir() com a lista "${campo}"`);
  }
}

function conferirEstado(estado) {
  if (estado === null || typeof estado !== 'object' || !Array.isArray(estado.rpas) || !Array.isArray(estado.grupos)) {
    throw new TypeError('estado inválido: esperava { de, ate, rpas, bairro, grupos }');
  }
}

function zerado(extra) {
  return { ...extra, total: 0, atendidos: 0, emAberto: 0, pctAtendidos: null, pctEmAberto: null };
}

/** "a", "a e b", "a, b e c". */
export function juntar(lista) {
  if (lista.length <= 1) return lista.join('');
  return `${lista.slice(0, -1).join(', ')} e ${lista.at(-1)}`;
}

/** Percentual de parte em total já formatado ("12,3%"; "-" quando o total é zero). */
function pctDe(parte, total) {
  return formatarPercentual(percentual(parte, total));
}

// ---------------------------------------------------------------------------
// Itens de cada gráfico

/**
 * Grupos do gráfico "Atendidos e em aberto em cada grupo de serviço".
 * Sem filtro de grupo: todos os grupos do recorte. Com filtro: só os
 * escolhidos, do maior para o menor.
 */
export function gruposDoGrafico(resumo, estado, dimensoes) {
  conferirResumo(resumo, 'porGrupo');
  conferirEstado(estado);
  if (estado.grupos.length === 0) return resumo.porGrupo;
  const porIndice = new Map(resumo.porGrupo.map((g) => [g.indice, g]));
  const grupos = dimensoes?.grupos ?? [];
  return estado.grupos
    .map(
      (g) =>
        porIndice.get(g) ?? zerado({ indice: g, grupo: grupos[g]?.nome ?? `Grupo ${g + 1}`, original: grupos[g]?.original ?? null }),
    )
    .sort((a, b) => b.total - a.total || a.indice - b.indice);
}

/**
 * RPAs do gráfico "Por RPA". Com bairro escolhido, só a RPA do bairro (ou
 * "sem RPA"), com os números do bairro; com RPA escolhida, só as escolhidas;
 * sem nenhum dos dois, todas as RPAs do recorte.
 */
export function rpasDoGrafico(resumo, estado, rpaDoBairro) {
  conferirResumo(resumo, 'porRpa');
  conferirEstado(estado);
  let rpas;
  if (estado.bairro !== null && estado.bairro !== undefined) rpas = [rpaDoBairro?.[estado.bairro] ?? null];
  else if (estado.rpas.length > 0) rpas = estado.rpas;
  else return resumo.porRpa;
  const porRpa = new Map(resumo.porRpa.map((x) => [x.rpa, x]));
  return rpas.map((rpa) => porRpa.get(rpa) ?? zerado({ rpa }));
}

/** Bairros do gráfico de bairros: com bairro escolhido, só ele, com os números do recorte. */
export function bairrosDoGrafico(resumo, estado, dimensoes) {
  conferirResumo(resumo, 'porBairro');
  conferirEstado(estado);
  if (estado.bairro === null || estado.bairro === undefined) return resumo.porBairro;
  const achado = resumo.porBairro.find((b) => b.indice === estado.bairro);
  if (achado) return [achado];
  const info = dimensoes?.bairros?.[estado.bairro];
  return [
    {
      indice: estado.bairro,
      bairro: info?.nome ?? `Bairro ${estado.bairro + 1}`,
      rpa: Number.isInteger(info?.rpa) ? info.rpa : null,
      total: 0,
      atendidos: 0,
      pctAtendidos: null,
    },
  ];
}

// ---------------------------------------------------------------------------
// Tamanho da amostra (n) de cada seção

export function textoNGrupos(lista, total, comFiltro) {
  const n = `n = ${formatarInteiro(total)} chamados`;
  if (!comFiltro) return `${n} em ${lista.length} grupos, ordenados pelo total`;
  if (lista.length === 1) return `${n} no grupo escolhido`;
  return `${n} nos ${lista.length} grupos escolhidos, ordenados pelo total`;
}

export function textoNRpas(lista, total, estado) {
  const n = `n = ${formatarInteiro(total)} chamados`;
  if (estado.bairro !== null && estado.bairro !== undefined) return `${n}, só do bairro escolhido`;
  if (estado.rpas.length === 1) return `${n} na RPA escolhida`;
  if (estado.rpas.length > 1) return `${n} nas ${estado.rpas.length} RPAs escolhidas`;
  return n;
}

export function textoNBairros(lista, total, comFiltro) {
  const n = `n = ${formatarInteiro(total)} chamados`;
  return comFiltro ? `${n} no bairro escolhido` : `${n} em ${lista.length} bairros`;
}

// ---------------------------------------------------------------------------
// Leituras

/** Faixa de % atendidos entre os itens com pelo menos MINIMO_PARA_COMPARAR chamados. */
function faixaAtendidos(itens, nome) {
  const comparaveis = itens.filter((x) => x.total >= MINIMO_PARA_COMPARAR && x.pctAtendidos !== null);
  if (comparaveis.length < 2) return null;
  const ordem = [...comparaveis].sort((a, b) => a.pctAtendidos - b.pctAtendidos);
  const menor = ordem[0];
  const maior = ordem.at(-1);
  return [
    { forte: formatarPercentual(menor.pctAtendidos) },
    ` (${nome(menor)}) a `,
    { forte: formatarPercentual(maior.pctAtendidos) },
    ` (${nome(maior)}). A base não registra o motivo dessa diferença.`,
  ];
}

/**
 * Leitura do gráfico de grupos. lista = itens mostrados (gruposDoGrafico),
 * total = chamados do recorte, comFiltro = há grupo escolhido.
 */
export function leituraGrupos(lista, total, comFiltro) {
  if (!Array.isArray(lista) || lista.length === 0 || !(total > 0)) return [];
  if (comFiltro && lista.length === 1) {
    const g = lista[0];
    return [
      { forte: g.grupo },
      ` tem ${formatarInteiro(g.total)} chamados neste recorte: `,
      { forte: formatarPercentual(g.pctAtendidos) },
      ` atendidos e ${formatarPercentual(g.pctEmAberto)} em aberto.`,
    ];
  }
  const partes = [];
  if (lista.length > 3) {
    const tres = lista.slice(0, 3);
    const soma = tres.reduce((s, g) => s + g.total, 0);
    const sujeito = comFiltro ? 'Entre os grupos escolhidos, os três com mais chamados' : 'Os três grupos com mais chamados';
    partes.push(`${sujeito} (${juntar(tres.map((g) => g.grupo))}) somam ${pctDe(soma, total)} do recorte. `);
  }
  const faixa = faixaAtendidos(lista, (g) => g.grupo);
  if (faixa) {
    const entre = comFiltro ? 'Entre os grupos escolhidos' : 'Entre os grupos';
    partes.push(`${entre} com pelo menos ${MINIMO_PARA_COMPARAR} chamados, a parcela atendida vai de `, ...faixa);
  }
  return partes;
}

function nomeRpa(x) {
  return x.rpa === null ? 'sem RPA' : `RPA ${x.rpa}`;
}

/** Leitura do gráfico por RPA (lista = rpasDoGrafico). */
export function leituraRpas(lista, total) {
  if (!Array.isArray(lista) || lista.length === 0 || !(total > 0)) return [];
  if (lista.length === 1) {
    const x = lista[0];
    return [
      { forte: x.rpa === null ? 'Sem RPA' : `RPA ${x.rpa}` },
      `: ${formatarInteiro(x.total)} chamados neste recorte, ${formatarPercentual(x.pctAtendidos)} atendidos.`,
    ];
  }
  const faixa = faixaAtendidos(
    lista.filter((x) => x.rpa !== null),
    nomeRpa,
  );
  return faixa ? ['A parcela atendida vai de ', ...faixa] : [];
}

/**
 * Leitura do gráfico de bairros (lista = bairrosDoGrafico). visiveis = quantos
 * bairros o gráfico mostra quando não há bairro escolhido.
 */
export function leituraBairros(lista, total, comFiltro, visiveis) {
  if (!Array.isArray(lista) || lista.length === 0 || !(total > 0)) return [];
  if (comFiltro) {
    const b = lista[0];
    return [
      { forte: b.bairro },
      ` tem ${formatarInteiro(b.total)} chamados neste recorte, com ${formatarPercentual(b.pctAtendidos)} atendidos.`,
    ];
  }
  if (lista.length <= visiveis) return [];
  const soma = lista.slice(0, visiveis).reduce((s, b) => s + b.total, 0);
  return [`Os ${visiveis} primeiros somam ${pctDe(soma, total)} dos chamados do recorte.`];
}
