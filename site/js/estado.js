/**
 * Estado dos filtros do painel: leitura e escrita na query string, alternâncias
 * feitas pelos cliques nos gráficos e etiquetas dos filtros ativos.
 *
 * Não mexe em DOM; roda igual no navegador e no Node.
 *
 * estado = { de, ate, rpas, bairro, grupos }
 *   de, ate  índices em dimensoes.meses, ou null (sem limite daquele lado)
 *   rpas     números de RPA em ordem crescente
 *   bairro   índice em dimensoes.bairros, ou null
 *   grupos   índices em dimensoes.grupos em ordem crescente
 *
 * Na URL: ?de=2025-01&ate=2025-12&rpa=6&bairro=boa-viagem&grupo=drenagem
 * Listas aceitam vírgula (rpa=1,6) ou o parâmetro repetido (rpa=1&rpa=6).
 * Valor que não existe nas dimensões é ignorado em silêncio.
 */

import { formatarMes } from './formato.js';

/** "Alto do Mandu / Sítio Grande" vira "alto-do-mandu-sitio-grande". */
export function slug(texto) {
  return String(texto ?? '')
    .normalize('NFD')
    .replace(/[\u0300-\u036f]/g, '')
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '');
}

/** Slugs únicos para uma lista de nomes; repetido ganha sufixo -2, -3... */
function slugsUnicos(nomes) {
  const usados = new Set();
  return nomes.map((nome, i) => {
    const base = slug(nome) || `item-${i + 1}`;
    let candidato = base;
    for (let k = 2; usados.has(candidato); k++) candidato = `${base}-${k}`;
    usados.add(candidato);
    return candidato;
  });
}

/** Tabelas de consulta que as outras funções usam; monte uma vez por carga de dados. */
export function criarCatalogo(dimensoes) {
  if (dimensoes === null || typeof dimensoes !== 'object' || !Array.isArray(dimensoes.meses)) {
    throw new TypeError('criarCatalogo espera o conteúdo do dimensoes.json');
  }
  const meses = dimensoes.meses;
  const bairros = Array.isArray(dimensoes.bairros) ? dimensoes.bairros : [];
  const grupos = Array.isArray(dimensoes.grupos) ? dimensoes.grupos : [];
  const slugBairro = slugsUnicos(bairros.map((b) => b?.nome));
  const slugGrupo = slugsUnicos(grupos.map((g) => g?.nome));
  const rpaDoBairro = bairros.map((b) => (b && Number.isInteger(b.rpa) ? b.rpa : null));
  const rpas = Array.isArray(dimensoes.rpas)
    ? dimensoes.rpas.filter(Number.isInteger)
    : [...new Set(rpaDoBairro.filter((r) => r !== null))];
  return {
    dimensoes,
    meses,
    ultimoMes: meses.length - 1,
    idxMes: new Map(meses.map((m, i) => [m, i])),
    slugBairro,
    idxBairro: new Map(slugBairro.map((s, i) => [s, i])),
    slugGrupo,
    idxGrupo: new Map(slugGrupo.map((s, i) => [s, i])),
    rpas: [...rpas].sort((a, b) => a - b),
    rpaDoBairro,
  };
}

export function estadoInicial() {
  return { de: null, ate: null, rpas: [], bairro: null, grupos: [] };
}

function ordenadosUnicos(lista) {
  return [...new Set(lista)].sort((a, b) => a - b);
}

/**
 * Deixa o estado na forma canônica: início igual ao primeiro mês vira null, fim
 * igual ao último vira null, início depois do fim troca de lugar, listas sem
 * repetição e em ordem, e bairro fora das RPAs escolhidas sai do filtro.
 */
export function normalizar(estado, catalogo) {
  const e = { ...estadoInicial(), ...(estado ?? {}) };
  const mesValido = (m) => Number.isInteger(m) && m >= 0 && m <= catalogo.ultimoMes;
  let de = mesValido(e.de) ? e.de : null;
  let ate = mesValido(e.ate) ? e.ate : null;
  if (de !== null && ate !== null && de > ate) [de, ate] = [ate, de];
  if (de === 0) de = null;
  if (ate === catalogo.ultimoMes) ate = null;

  const rpasValidas = new Set(catalogo.rpas);
  const rpas = ordenadosUnicos((Array.isArray(e.rpas) ? e.rpas : []).filter((r) => rpasValidas.has(r)));

  const nBairros = catalogo.slugBairro.length;
  let bairro = Number.isInteger(e.bairro) && e.bairro >= 0 && e.bairro < nBairros ? e.bairro : null;
  if (bairro !== null && rpas.length > 0 && !rpas.includes(catalogo.rpaDoBairro[bairro])) bairro = null;

  const nGrupos = catalogo.slugGrupo.length;
  const grupos = ordenadosUnicos(
    (Array.isArray(e.grupos) ? e.grupos : []).filter((g) => Number.isInteger(g) && g >= 0 && g < nGrupos),
  );
  return { de, ate, rpas, bairro, grupos };
}

function comoParametros(busca) {
  if (busca instanceof URLSearchParams) return busca;
  if (busca === undefined || busca === null) return new URLSearchParams();
  return new URLSearchParams(String(busca));
}

function valores(params, nome) {
  return params
    .getAll(nome)
    .flatMap((v) => v.split(','))
    .map((v) => v.trim().toLowerCase())
    .filter(Boolean);
}

/** Lê o estado de uma query string ("?de=..." ou "de=...") ou de um URLSearchParams. */
export function lerEstado(busca, catalogo) {
  const params = comoParametros(busca);
  const primeiroMes = (nome) => {
    for (const v of valores(params, nome)) if (catalogo.idxMes.has(v)) return catalogo.idxMes.get(v);
    return null;
  };
  const rpas = [];
  for (const v of valores(params, 'rpa')) {
    const numero = /^(?:rpa-?)?(\d{1,2})$/.exec(v);
    if (numero) rpas.push(Number(numero[1]));
  }
  let bairro = null;
  for (const v of valores(params, 'bairro')) {
    if (catalogo.idxBairro.has(v)) {
      bairro = catalogo.idxBairro.get(v);
      break;
    }
  }
  const grupos = valores(params, 'grupo')
    .filter((v) => catalogo.idxGrupo.has(v))
    .map((v) => catalogo.idxGrupo.get(v));
  return normalizar({ de: primeiroMes('de'), ate: primeiroMes('ate'), rpas, bairro, grupos }, catalogo);
}

/** Query string do estado, sem o "?"; vazia quando não há filtro. */
export function escreverEstado(estado, catalogo) {
  const e = normalizar(estado, catalogo);
  const partes = [];
  if (e.de !== null) partes.push(`de=${catalogo.meses[e.de]}`);
  if (e.ate !== null) partes.push(`ate=${catalogo.meses[e.ate]}`);
  if (e.rpas.length > 0) partes.push(`rpa=${e.rpas.join(',')}`);
  if (e.bairro !== null) partes.push(`bairro=${catalogo.slugBairro[e.bairro]}`);
  if (e.grupos.length > 0) partes.push(`grupo=${e.grupos.map((g) => catalogo.slugGrupo[g]).join(',')}`);
  return partes.join('&');
}

/** Objeto de filtro no formato que filtrar() de dados.js aceita. */
export function paraFiltro(estado) {
  return {
    mesInicio: estado.de,
    mesFim: estado.ate,
    rpas: [...estado.rpas],
    bairros: estado.bairro === null ? [] : [estado.bairro],
    grupos: [...estado.grupos],
  };
}

export function temFiltro(estado) {
  return (
    estado.de !== null ||
    estado.ate !== null ||
    estado.rpas.length > 0 ||
    estado.bairro !== null ||
    estado.grupos.length > 0
  );
}

/** Cópia do estado sem os campos pedidos ('periodo', 'rpas', 'bairro', 'grupos'). */
export function semCampos(estado, ...campos) {
  const e = { ...estado, rpas: [...estado.rpas], grupos: [...estado.grupos] };
  for (const campo of campos) {
    if (campo === 'periodo') {
      e.de = null;
      e.ate = null;
    } else if (campo === 'rpas') e.rpas = [];
    else if (campo === 'bairro') e.bairro = null;
    else if (campo === 'grupos') e.grupos = [];
    else throw new RangeError(`campo de filtro desconhecido: ${campo}`);
  }
  return e;
}

/** Intervalo efetivo de meses (sempre com início e fim). */
export function periodoEfetivo(estado, catalogo) {
  return { inicio: estado.de ?? 0, fim: estado.ate ?? catalogo.ultimoMes };
}

/** Primeiro e último índice de mês de um ano nas dimensões, ou null se o ano não existe. */
export function mesesDoAno(ano, catalogo) {
  let inicio = null;
  let fim = null;
  catalogo.meses.forEach((m, i) => {
    if (Number(m.slice(0, 4)) === ano) {
      if (inicio === null) inicio = i;
      fim = i;
    }
  });
  return inicio === null ? null : { inicio, fim };
}

/** Anos presentes nas dimensões, em ordem. */
export function anosDisponiveis(catalogo) {
  return [...new Set(catalogo.meses.map((m) => Number(m.slice(0, 4))))];
}

/** Ano cujo intervalo coincide com o período filtrado, ou null. */
export function anoSelecionado(estado, catalogo) {
  if (estado.de === null && estado.ate === null) return null;
  const { inicio, fim } = periodoEfetivo(estado, catalogo);
  for (const ano of anosDisponiveis(catalogo)) {
    const r = mesesDoAno(ano, catalogo);
    if (r.inicio === inicio && r.fim === fim) return ano;
  }
  return null;
}

/** Índice do mês quando o período filtrado é um mês só, ou null. */
export function mesSelecionado(estado, catalogo) {
  if (estado.de === null && estado.ate === null) return null;
  const { inicio, fim } = periodoEfetivo(estado, catalogo);
  return inicio === fim ? inicio : null;
}

export function definirPeriodo(estado, de, ate, catalogo) {
  return normalizar({ ...estado, de, ate }, catalogo);
}

function alternarNaLista(lista, valor) {
  return lista.includes(valor) ? lista.filter((v) => v !== valor) : [...lista, valor];
}

export function alternarRpa(estado, rpa, catalogo) {
  return normalizar({ ...estado, rpas: alternarNaLista(estado.rpas, rpa) }, catalogo);
}

export function alternarGrupo(estado, grupo, catalogo) {
  return normalizar({ ...estado, grupos: alternarNaLista(estado.grupos, grupo) }, catalogo);
}

/** Escolhe o bairro, ou tira o filtro se ele já estava escolhido. */
export function alternarBairro(estado, bairro, catalogo) {
  return normalizar({ ...estado, bairro: estado.bairro === bairro ? null : bairro }, catalogo);
}

/** Período de um mês só; clicar de novo no mesmo mês tira o filtro de período. */
export function alternarMes(estado, mes, catalogo) {
  if (mesSelecionado(estado, catalogo) === mes) return definirPeriodo(estado, null, null, catalogo);
  return definirPeriodo(estado, mes, mes, catalogo);
}

/** Período do ano inteiro (o que houver dele nos dados); de novo no mesmo ano, tira o filtro. */
export function alternarAno(estado, ano, catalogo) {
  const r = mesesDoAno(ano, catalogo);
  if (r === null) return normalizar(estado, catalogo);
  if (anoSelecionado(estado, catalogo) === ano) return definirPeriodo(estado, null, null, catalogo);
  return definirPeriodo(estado, r.inicio, r.fim, catalogo);
}

/** Texto do período filtrado: "2025", "mar/2025" ou "jan/2025 a jun/2025". */
export function textoPeriodo(estado, catalogo) {
  const ano = anoSelecionado(estado, catalogo);
  if (ano !== null) return String(ano);
  const { inicio, fim } = periodoEfetivo(estado, catalogo);
  if (inicio === fim) return formatarMes(catalogo.meses[inicio]);
  return `${formatarMes(catalogo.meses[inicio])} a ${formatarMes(catalogo.meses[fim])}`;
}

/** Filtros ativos como etiquetas: [{ campo, valor, texto }]. */
export function etiquetas(estado, catalogo) {
  const dim = catalogo.dimensoes;
  const lista = [];
  if (estado.de !== null || estado.ate !== null) {
    lista.push({ campo: 'periodo', valor: null, texto: textoPeriodo(estado, catalogo) });
  }
  for (const rpa of estado.rpas) lista.push({ campo: 'rpas', valor: rpa, texto: `RPA ${rpa}` });
  if (estado.bairro !== null) {
    lista.push({ campo: 'bairro', valor: estado.bairro, texto: dim.bairros[estado.bairro].nome });
  }
  for (const g of estado.grupos) lista.push({ campo: 'grupos', valor: g, texto: dim.grupos[g].nome });
  return lista;
}

/** Tira do estado o filtro que a etiqueta representa. */
export function removerEtiqueta(estado, etiqueta, catalogo) {
  const { campo, valor } = etiqueta ?? {};
  if (campo === 'periodo') return definirPeriodo(estado, null, null, catalogo);
  if (campo === 'rpas') return normalizar({ ...estado, rpas: estado.rpas.filter((r) => r !== valor) }, catalogo);
  if (campo === 'bairro') return normalizar({ ...estado, bairro: null }, catalogo);
  if (campo === 'grupos') {
    return normalizar({ ...estado, grupos: estado.grupos.filter((g) => g !== valor) }, catalogo);
  }
  return normalizar(estado, catalogo);
}
