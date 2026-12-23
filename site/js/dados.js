/**
 * Núcleo de cálculo do painel: lê o chamados.bin, filtra e resume.
 *
 * Não mexe em DOM; roda igual no navegador e no Node (os testes usam o Node).
 * O layout do arquivo está descrito em scripts/exportar_painel.py.
 *
 * Medianas e percentis são sempre recalculados a partir dos chamados
 * selecionados (por contagem de dias), com a mesma definição do DuckDB:
 * median = quantile_cont(0,5); quantile_cont interpola linearmente entre os
 * dois valores vizinhos da posição (n - 1) * q.
 */

export const MAGIC = 'R156';
export const VERSAO = 1;
export const TAMANHO_CABECALHO = 16;
export const DIAS_NULO = 0xffff;
export const GRUPO_ILUMINACAO = 'ILUMINACAO PUBLICA';
export const GRUPO_DRENAGEM = 'DRENAGEM';

export const FAIXAS_DIAS = Object.freeze([
  Object.freeze({ faixa: '0 dia', min: 0, max: 0 }),
  Object.freeze({ faixa: '1 a 3 dias', min: 1, max: 3 }),
  Object.freeze({ faixa: '4 a 7 dias', min: 4, max: 7 }),
  Object.freeze({ faixa: '8 a 30 dias', min: 8, max: 30 }),
  Object.freeze({ faixa: '31 a 90 dias', min: 31, max: 90 }),
  Object.freeze({ faixa: '91 dias ou mais', min: 91, max: Infinity }),
]);

const CAMPOS_DIMENSOES = ['meses', 'bairros', 'grupos', 'situacoes'];
const MAX_CATEGORIAS = 256;

/** Erro de arquivo ou de dimensões fora do formato esperado. */
export class ErroDados extends Error {
  constructor(mensagem) {
    super(mensagem);
    this.name = 'ErroDados';
  }
}

/** Percentual de parte em total (0 a 100); null quando o total é zero. */
export function percentual(parte, total) {
  return total > 0 ? (100 * parte) / total : null;
}

// ---------------------------------------------------------------------------
// Estatística

/**
 * quantile_cont do DuckDB sobre uma lista já ordenada em ordem crescente.
 * Devolve null para lista vazia.
 */
export function quantilCont(ordenados, q) {
  if (!(q >= 0 && q <= 1)) throw new RangeError(`quantil fora de [0, 1]: ${q}`);
  const n = ordenados.length;
  if (n === 0) return null;
  const rn = (n - 1) * q;
  const lo = Math.floor(rn);
  const hi = Math.ceil(rn);
  if (lo === hi) return ordenados[lo];
  return ordenados[lo] + (ordenados[hi] - ordenados[lo]) * (rn - lo);
}

/** median do DuckDB: valor do meio, ou média dos dois centrais quando n é par. */
export function mediana(ordenados) {
  return quantilCont(ordenados, 0.5);
}

/** Valor na posição k (base zero) da lista ordenada descrita pelo histograma. */
function valorNaPosicao(histograma, k) {
  let acumulado = 0;
  for (let valor = 0; valor < histograma.length; valor++) {
    acumulado += histograma[valor];
    if (acumulado > k) return valor;
  }
  throw new RangeError(`posição ${k} além do total do histograma`);
}

/** quantile_cont calculado a partir de um histograma (índice = valor, conteúdo = contagem). */
export function quantilHistograma(histograma, n, q) {
  if (!(q >= 0 && q <= 1)) throw new RangeError(`quantil fora de [0, 1]: ${q}`);
  if (n === 0) return null;
  const rn = (n - 1) * q;
  const lo = Math.floor(rn);
  const hi = Math.ceil(rn);
  const vlo = valorNaPosicao(histograma, lo);
  if (lo === hi) return vlo;
  const vhi = valorNaPosicao(histograma, hi);
  return vlo + (vhi - vlo) * (rn - lo);
}

function estatisticasDias(histograma) {
  let n = 0;
  let soma = 0;
  let somaAcima90 = 0;
  let ate3 = 0;
  let maximo = null;
  const faixas = FAIXAS_DIAS.map(() => 0);
  for (let d = 0; d < histograma.length; d++) {
    const c = histograma[d];
    if (c === 0) continue;
    n += c;
    soma += c * d;
    maximo = d;
    if (d <= 3) ate3 += c;
    if (d > 90) somaAcima90 += c * d;
    for (let f = 0; f < FAIXAS_DIAS.length; f++) {
      if (d >= FAIXAS_DIAS[f].min && d <= FAIXAS_DIAS[f].max) {
        faixas[f] += c;
        break;
      }
    }
  }
  return {
    n,
    media: n > 0 ? soma / n : null,
    mediana: quantilHistograma(histograma, n, 0.5),
    p75: quantilHistograma(histograma, n, 0.75),
    p90: quantilHistograma(histograma, n, 0.9),
    maximo,
    pctAte3Dias: percentual(ate3, n),
    faixas: FAIXAS_DIAS.map((f, i) => ({ faixa: f.faixa, total: faixas[i], pct: percentual(faixas[i], n) })),
    somaDias: soma,
    pctDiasAcima90: percentual(somaAcima90, soma),
  };
}

// ---------------------------------------------------------------------------
// Decodificação

function comoBytes(entrada) {
  if (entrada instanceof ArrayBuffer) return new Uint8Array(entrada);
  if (ArrayBuffer.isView(entrada)) {
    return new Uint8Array(entrada.buffer, entrada.byteOffset, entrada.byteLength);
  }
  throw new TypeError('decodificar espera um ArrayBuffer (ou um Uint8Array/Buffer)');
}

function validarDimensoes(dimensoes) {
  if (dimensoes === null || typeof dimensoes !== 'object' || Array.isArray(dimensoes)) {
    throw new ErroDados('dimensões ausentes ou em formato inválido');
  }
  if (dimensoes.versao !== undefined && dimensoes.versao !== VERSAO) {
    throw new ErroDados(`versão das dimensões (${dimensoes.versao}) diferente da esperada (${VERSAO})`);
  }
  for (const campo of CAMPOS_DIMENSOES) {
    const lista = dimensoes[campo];
    if (!Array.isArray(lista)) throw new ErroDados(`dimensões sem a lista "${campo}"`);
    if (lista.length > MAX_CATEGORIAS) {
      throw new ErroDados(`"${campo}" tem ${lista.length} itens; o formato aceita até ${MAX_CATEGORIAS}`);
    }
  }
  for (const mes of dimensoes.meses) {
    if (typeof mes !== 'string' || !/^\d{4}-\d{2}$/.test(mes)) {
      throw new ErroDados(`mês fora do formato AAAA-MM nas dimensões: ${JSON.stringify(mes)}`);
    }
  }
}

function conferirIndices(coluna, tamanho, nome) {
  let maior = -1;
  for (let i = 0; i < coluna.length; i++) if (coluna[i] > maior) maior = coluna[i];
  if (maior >= tamanho) {
    throw new ErroDados(`índice de ${nome} (${maior}) fora das dimensões (${tamanho} itens)`);
  }
}

/**
 * Valida o cabeçalho e devolve as colunas como TypedArrays, junto com as dimensões.
 *
 * @param {ArrayBuffer|ArrayBufferView} arrayBuffer conteúdo do chamados.bin
 * @param {object} dimensoes conteúdo do dimensoes.json
 */
export function decodificar(arrayBuffer, dimensoes) {
  validarDimensoes(dimensoes);
  const bytes = comoBytes(arrayBuffer);
  if (bytes.byteLength < TAMANHO_CABECALHO) {
    throw new ErroDados(
      `arquivo com ${bytes.byteLength} bytes, menor que o cabeçalho de ${TAMANHO_CABECALHO}`,
    );
  }
  const assinatura = String.fromCharCode(bytes[0], bytes[1], bytes[2], bytes[3]);
  if (assinatura !== MAGIC) {
    throw new ErroDados(`assinatura inválida: esperava "${MAGIC}", veio ${JSON.stringify(assinatura)}`);
  }
  if (bytes[4] !== VERSAO) {
    throw new ErroDados(`versão do arquivo (${bytes[4]}) diferente da esperada (${VERSAO})`);
  }
  const visao = new DataView(bytes.buffer, bytes.byteOffset, bytes.byteLength);
  const n = visao.getUint32(6, true);
  const esperado = TAMANHO_CABECALHO + 6 * n;
  if (bytes.byteLength !== esperado) {
    throw new ErroDados(
      `tamanho não bate com o cabeçalho: N = ${n} pede ${esperado} bytes, o arquivo tem ${bytes.byteLength}`,
    );
  }

  let pos = TAMANHO_CABECALHO;
  const proximaColuna = () => {
    const coluna = bytes.slice(pos, pos + n); // cópia alinhada, independente do buffer de entrada
    pos += n;
    return coluna;
  };
  const mes = proximaColuna();
  const bairro = proximaColuna();
  const grupo = proximaColuna();
  const situacao = proximaColuna();
  const dias = new Uint16Array(n);
  let maxDias = -1;
  for (let i = 0; i < n; i++) {
    const d = visao.getUint16(pos + 2 * i, true);
    dias[i] = d;
    if (d !== DIAS_NULO && d > maxDias) maxDias = d;
  }

  conferirIndices(mes, dimensoes.meses.length, 'mês');
  conferirIndices(bairro, dimensoes.bairros.length, 'bairro');
  conferirIndices(grupo, dimensoes.grupos.length, 'grupo');
  conferirIndices(situacao, dimensoes.situacoes.length, 'situação');

  return {
    n,
    mes,
    bairro,
    grupo,
    situacao,
    dias,
    dimensoes,
    maxDias,
    atendida: Uint8Array.from(dimensoes.situacoes, (s) => (s && s.atendida ? 1 : 0)),
    rpaDoBairro: dimensoes.bairros.map((b) => (b && Number.isInteger(b.rpa) ? b.rpa : null)),
    anoDoMes: dimensoes.meses.map((m) => Number(m.slice(0, 4))),
  };
}

// ---------------------------------------------------------------------------
// Filtro

function conferirDados(dados) {
  if (dados === null || typeof dados !== 'object' || !(dados.mes instanceof Uint8Array)) {
    throw new TypeError('dados inválidos: use o retorno de decodificar()');
  }
}

function indiceDeMes(valor, padrao, total, nome) {
  if (valor === undefined || valor === null) return padrao;
  if (!Number.isInteger(valor) || valor < 0 || valor >= total) {
    throw new RangeError(`filtro.${nome} fora do intervalo de meses (0 a ${total - 1}): ${valor}`);
  }
  return valor;
}

function listaDeIndices(valor, nome, limite) {
  if (valor === undefined || valor === null) return [];
  if (!Array.isArray(valor)) throw new TypeError(`filtro.${nome} deve ser uma lista`);
  for (const v of valor) {
    if (!Number.isInteger(v)) {
      throw new TypeError(`filtro.${nome} só aceita números inteiros (veio ${JSON.stringify(v)})`);
    }
    if (limite !== undefined && (v < 0 || v >= limite)) {
      throw new RangeError(`filtro.${nome} tem índice fora das dimensões: ${v}`);
    }
  }
  return valor;
}

/**
 * Seleciona as linhas que passam no filtro.
 *
 * filtro = { mesInicio, mesFim, rpas, bairros, grupos }; meses são índices em
 * dimensoes.meses (null = sem limite) e listas vazias não filtram. RPA e bairro
 * se combinam com "e": o bairro precisa estar na lista e numa das RPAs. Bairro
 * sem RPA só entra quando não há filtro de RPA.
 *
 * Devolve { indices: Uint32Array, mesInicio, mesFim }, que resumir() aceita.
 */
export function filtrar(dados, filtro) {
  conferirDados(dados);
  if (filtro !== undefined && filtro !== null && (typeof filtro !== 'object' || Array.isArray(filtro))) {
    throw new TypeError('filtro deve ser um objeto');
  }
  const f = filtro ?? {};
  const { meses, bairros, grupos } = dados.dimensoes;
  const mesInicio = indiceDeMes(f.mesInicio, 0, meses.length, 'mesInicio');
  const mesFim = indiceDeMes(f.mesFim, meses.length - 1, meses.length, 'mesFim');
  const rpas = new Set(listaDeIndices(f.rpas, 'rpas'));
  const bairrosSel = new Set(listaDeIndices(f.bairros, 'bairros', bairros.length));
  const gruposSel = new Set(listaDeIndices(f.grupos, 'grupos', grupos.length));

  const bairroOk = new Uint8Array(bairros.length);
  for (let b = 0; b < bairros.length; b++) {
    const rpa = dados.rpaDoBairro[b];
    const passaRpa = rpas.size === 0 || (rpa !== null && rpas.has(rpa));
    const passaBairro = bairrosSel.size === 0 || bairrosSel.has(b);
    bairroOk[b] = passaRpa && passaBairro ? 1 : 0;
  }
  const grupoOk = new Uint8Array(grupos.length);
  for (let g = 0; g < grupos.length; g++) grupoOk[g] = gruposSel.size === 0 || gruposSel.has(g) ? 1 : 0;

  const indices = new Uint32Array(dados.n);
  let k = 0;
  if (mesInicio <= mesFim) {
    const { mes, bairro, grupo } = dados;
    for (let i = 0; i < dados.n; i++) {
      const m = mes[i];
      if (m < mesInicio || m > mesFim) continue;
      if (bairroOk[bairro[i]] && grupoOk[grupo[i]]) indices[k++] = i;
    }
  }
  return { indices: indices.slice(0, k), mesInicio, mesFim };
}

// ---------------------------------------------------------------------------
// Resumo

function lerSelecao(dados, selecao) {
  const ultimo = dados.dimensoes.meses.length - 1;
  if (selecao === undefined || selecao === null) return { indices: null, mesInicio: 0, mesFim: ultimo };
  if (Array.isArray(selecao) || ArrayBuffer.isView(selecao)) {
    return { indices: selecao, mesInicio: 0, mesFim: ultimo };
  }
  if (typeof selecao === 'object' && (Array.isArray(selecao.indices) || ArrayBuffer.isView(selecao.indices))) {
    return {
      indices: selecao.indices,
      mesInicio: selecao.mesInicio ?? 0,
      mesFim: selecao.mesFim ?? ultimo,
    };
  }
  throw new TypeError('seleção inválida: use o retorno de filtrar() ou uma lista de índices');
}

function totaisComPct(total, atendidos) {
  const emAberto = total - atendidos;
  return {
    total,
    atendidos,
    emAberto,
    pctAtendidos: percentual(atendidos, total),
    pctEmAberto: percentual(emAberto, total),
  };
}

/**
 * Todos os números que o painel mostra, calculados sobre a seleção.
 *
 * Listas por grupo, bairro e RPA trazem só o que tem chamado na seleção; por mês
 * e por ano cobrem todo o intervalo de meses (com zero onde não há chamado); por
 * situação traz todas as situações das dimensões. Percentuais vão de 0 a 100 e
 * ficam null quando a base é zero.
 */
export function resumir(dados, selecao) {
  conferirDados(dados);
  const { indices, mesInicio, mesFim } = lerSelecao(dados, selecao);
  const dim = dados.dimensoes;
  const nMeses = dim.meses.length;
  const nBairros = dim.bairros.length;
  const nGrupos = dim.grupos.length;
  const nSituacoes = dim.situacoes.length;

  // anos do intervalo e quantos meses de cada um estão dentro dele
  const anos = [];
  const mesesNoAno = new Map();
  const anoIdxDoMes = new Int16Array(nMeses).fill(-1);
  for (let m = Math.max(0, mesInicio); m <= Math.min(mesFim, nMeses - 1); m++) {
    const ano = dados.anoDoMes[m];
    if (!mesesNoAno.has(ano)) {
      mesesNoAno.set(ano, 0);
      anos.push(ano);
    }
    mesesNoAno.set(ano, mesesNoAno.get(ano) + 1);
    anoIdxDoMes[m] = anos.length - 1;
  }

  const totGrupo = new Uint32Array(nGrupos);
  const atGrupo = new Uint32Array(nGrupos);
  const totMes = new Uint32Array(nMeses);
  const atMes = new Uint32Array(nMeses);
  const totBairro = new Uint32Array(nBairros);
  const atBairro = new Uint32Array(nBairros);
  const totSituacao = new Uint32Array(nSituacoes);
  const tamHist = dados.maxDias + 1;
  const histograma = new Uint32Array(tamHist);
  const histAno = anos.map(() => new Uint32Array(tamHist));

  const { mes, bairro, grupo, situacao, dias, atendida, n } = dados;
  const total = indices ? indices.length : n;
  for (let k = 0; k < total; k++) {
    const i = indices ? indices[k] : k;
    if (!(i >= 0 && i < n)) throw new RangeError(`índice de linha fora do arquivo: ${i}`);
    const m = mes[i];
    const g = grupo[i];
    const b = bairro[i];
    const s = situacao[i];
    totGrupo[g]++;
    totMes[m]++;
    totBairro[b]++;
    totSituacao[s]++;
    if (atendida[s]) {
      atGrupo[g]++;
      atMes[m]++;
      atBairro[b]++;
      const d = dias[i];
      if (d !== DIAS_NULO) {
        histograma[d]++;
        const a = anoIdxDoMes[m];
        if (a >= 0) histAno[a][d]++;
      }
    }
  }

  let atendidos = 0;
  for (let g = 0; g < nGrupos; g++) atendidos += atGrupo[g];

  const porTotal = (a, b) => b.total - a.total || a.indice - b.indice;

  const porGrupo = [];
  for (let g = 0; g < nGrupos; g++) {
    if (totGrupo[g] === 0) continue;
    porGrupo.push({
      indice: g,
      grupo: dim.grupos[g].nome,
      original: dim.grupos[g].original,
      ...totaisComPct(totGrupo[g], atGrupo[g]),
    });
  }
  porGrupo.sort(porTotal);

  const destaque = (original) => {
    const g = dim.grupos.findIndex((x) => x.original === original);
    const t = g >= 0 ? totGrupo[g] : 0;
    const a = g >= 0 ? atGrupo[g] : 0;
    return { ...totaisComPct(t, a), pctDoTotal: percentual(t, total) };
  };
  const iluminacao = destaque(GRUPO_ILUMINACAO);
  const drenagem = destaque(GRUPO_DRENAGEM);
  const semIluminacao = totaisComPct(total - iluminacao.total, atendidos - iluminacao.atendidos);

  const porMes = [];
  for (let m = Math.max(0, mesInicio); m <= Math.min(mesFim, nMeses - 1); m++) {
    porMes.push({
      indice: m,
      mes: dim.meses[m],
      total: totMes[m],
      atendidos: atMes[m],
      emAberto: totMes[m] - atMes[m],
      parcial: dim.meses[m] === dim.mes_parcial,
    });
  }

  const porBairro = [];
  const rpaTot = new Map();
  const rpaAt = new Map();
  for (let b = 0; b < nBairros; b++) {
    if (totBairro[b] === 0) continue;
    const rpa = dados.rpaDoBairro[b];
    porBairro.push({
      indice: b,
      bairro: dim.bairros[b].nome,
      rpa,
      total: totBairro[b],
      atendidos: atBairro[b],
      pctAtendidos: percentual(atBairro[b], totBairro[b]),
    });
    rpaTot.set(rpa, (rpaTot.get(rpa) ?? 0) + totBairro[b]);
    rpaAt.set(rpa, (rpaAt.get(rpa) ?? 0) + atBairro[b]);
  }
  porBairro.sort(porTotal);

  const ordemRpa = [...rpaTot.keys()].sort((a, b) => (a === null) - (b === null) || a - b);
  const porRpa = ordemRpa.map((rpa) => ({ rpa, ...totaisComPct(rpaTot.get(rpa), rpaAt.get(rpa)) }));

  const idxParcial = dim.mes_parcial == null ? -1 : dim.meses.indexOf(dim.mes_parcial);
  const porAno = anos.map((ano, a) => {
    let t = 0;
    let at = 0;
    for (let m = Math.max(0, mesInicio); m <= Math.min(mesFim, nMeses - 1); m++) {
      if (anoIdxDoMes[m] === a) {
        t += totMes[m];
        at += atMes[m];
      }
    }
    const est = estatisticasDias(histAno[a]);
    const temParcial =
      idxParcial >= mesInicio && idxParcial <= mesFim && dados.anoDoMes[idxParcial] === ano;
    return {
      ano,
      ...totaisComPct(t, at),
      nDias: est.n,
      diasMediana: est.mediana,
      diasMedia: est.media,
      parcial: mesesNoAno.get(ano) < 12 || temParcial,
    };
  });

  const porSituacao = dim.situacoes.map((s, i) => ({
    indice: i,
    situacao: s.nome,
    atendida: Boolean(s.atendida),
    total: totSituacao[i],
    pct: percentual(totSituacao[i], total),
  }));

  return {
    periodo: {
      mesInicio,
      mesFim,
      inicio: dim.meses[mesInicio] ?? null,
      fim: dim.meses[mesFim] ?? null,
    },
    ...totaisComPct(total, atendidos),
    porGrupo,
    destaques: { iluminacao, drenagem, semIluminacao },
    porMes,
    porBairro,
    porRpa,
    porAno,
    tempo: estatisticasDias(histograma),
    porSituacao,
  };
}
