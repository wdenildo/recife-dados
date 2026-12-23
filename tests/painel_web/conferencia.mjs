// Confere os números de resumir() com valores esperados calculados direto na gold
// pelo DuckDB. Quem gera o JSON de valores esperados é tests/test_painel_conferencia.py.
//
// Uso: node tests/painel_web/conferencia.mjs ESPERADO.json [PASTA_DOS_DADOS]
// A pasta dos dados é site/dados quando não informada.

import { readFileSync } from 'node:fs';
import path from 'node:path';
import { fileURLToPath } from 'node:url';

import { decodificar, filtrar, resumir } from '../../site/js/dados.js';
import { formatarInteiro, formatarNumero, formatarPercentual } from '../../site/js/formato.js';

const RAIZ = path.resolve(path.dirname(fileURLToPath(import.meta.url)), '..', '..');
const TOLERANCIA = 1e-9;
const MAX_ERROS_POR_CASO = 25;

const FORMATOS = {
  inteiro: formatarInteiro,
  percentual: (v) => formatarPercentual(v, 1),
  decimal1: (v) => formatarNumero(v, 1),
  decimal0: (v) => formatarNumero(v, 0),
};

function quase(obtido, esperado) {
  if (obtido === esperado) return true;
  if (typeof obtido !== 'number' || typeof esperado !== 'number') return false;
  if (!Number.isFinite(obtido) || !Number.isFinite(esperado)) return false;
  return Math.abs(obtido - esperado) <= TOLERANCIA * Math.max(Math.abs(obtido), Math.abs(esperado));
}

function comparar(obtido, esperado, caminho, erros) {
  const ehObjeto = (x) => x !== null && typeof x === 'object';
  if (!ehObjeto(esperado)) {
    if (!quase(obtido, esperado)) {
      erros.push(`${caminho}: esperado ${JSON.stringify(esperado)}, obtido ${JSON.stringify(obtido)}`);
    }
    return;
  }
  if (!ehObjeto(obtido)) {
    erros.push(`${caminho}: esperado um objeto, obtido ${JSON.stringify(obtido)}`);
    return;
  }
  for (const chave of Object.keys(esperado)) {
    if (!(chave in obtido)) erros.push(`${caminho}.${chave}: ausente no resultado`);
    else comparar(obtido[chave], esperado[chave], `${caminho}.${chave}`, erros);
  }
  for (const chave of Object.keys(obtido)) {
    if (!(chave in esperado)) erros.push(`${caminho}.${chave}: sobrando no resultado`);
  }
}

function escolher(objeto, campos) {
  return Object.fromEntries(campos.map((c) => [c, objeto[c]]));
}

function porRotulo(lista, rotulo, campos, erros, nome) {
  const saida = {};
  for (const item of lista) {
    const chave = String(item[rotulo]);
    if (chave in saida) erros.push(`${nome}: rótulo repetido "${chave}"`);
    saida[chave] = escolher(item, campos);
  }
  return saida;
}

/** Converte a saída de resumir() para o mesmo formato do JSON de valores esperados. */
function noFormatoEsperado(r, erros) {
  const totais = ['total', 'atendidos', 'emAberto', 'pctAtendidos', 'pctEmAberto'];
  return {
    ...escolher(r, totais),
    porGrupo: porRotulo(r.porGrupo, 'grupo', totais, erros, 'porGrupo'),
    porMes: porRotulo(r.porMes, 'mes', ['total', 'atendidos', 'emAberto'], erros, 'porMes'),
    porBairro: porRotulo(r.porBairro, 'bairro', ['total', 'atendidos', 'pctAtendidos'], erros, 'porBairro'),
    porRpa: porRotulo(r.porRpa, 'rpa', ['total', 'atendidos', 'pctAtendidos'], erros, 'porRpa'),
    porAno: porRotulo(
      r.porAno,
      'ano',
      ['total', 'atendidos', 'pctAtendidos', 'pctEmAberto', 'diasMediana', 'diasMedia'],
      erros,
      'porAno',
    ),
    tempo: {
      ...escolher(r.tempo, ['n', 'media', 'mediana', 'p75', 'p90', 'maximo', 'pctAte3Dias', 'pctDiasAcima90']),
      faixas: porRotulo(r.tempo.faixas, 'faixa', ['total', 'pct'], erros, 'faixas'),
    },
    porSituacao: porRotulo(r.porSituacao, 'situacao', ['total', 'pct'], erros, 'porSituacao'),
    destaques: {
      iluminacao: escolher(r.destaques.iluminacao, ['total', 'pctDoTotal', 'pctAtendidos', 'pctEmAberto']),
      drenagem: escolher(r.destaques.drenagem, ['total', 'pctDoTotal', 'pctAtendidos', 'pctEmAberto']),
      semIluminacao: escolher(r.destaques.semIluminacao, ['total', 'pctAtendidos']),
    },
  };
}

function valorNoCaminho(objeto, caminho) {
  return caminho.split('.').reduce((atual, parte) => (atual == null ? undefined : atual[parte]), objeto);
}

function conferirFixos(dados, fixos) {
  const r = resumir(dados, filtrar(dados, {}));
  const erros = [];
  for (const { caminho, formato, valor } of fixos) {
    const formatar = FORMATOS[formato];
    if (!formatar) {
      erros.push(`${caminho}: formato desconhecido "${formato}"`);
      continue;
    }
    const obtido = formatar(valorNoCaminho(r, caminho));
    if (obtido !== valor) erros.push(`${caminho}: esperado "${valor}", obtido "${obtido}"`);
  }
  return erros;
}

function carregar(pastaDados) {
  const dimensoes = JSON.parse(readFileSync(path.join(pastaDados, 'dimensoes.json'), 'utf8'));
  return decodificar(readFileSync(path.join(pastaDados, 'chamados.bin')), dimensoes);
}

function principal(argumentos) {
  const [arquivoEsperado, pastaDados = path.join(RAIZ, 'site', 'dados')] = argumentos;
  if (!arquivoEsperado) {
    console.error('uso: node tests/painel_web/conferencia.mjs ESPERADO.json [PASTA_DOS_DADOS]');
    return 2;
  }
  let esperado;
  let dados;
  try {
    esperado = JSON.parse(readFileSync(arquivoEsperado, 'utf8'));
    dados = carregar(pastaDados);
  } catch (erro) {
    console.error(`não consegui carregar os arquivos: ${erro.message}`);
    return 2;
  }

  let falhas = 0;
  for (const caso of esperado.casos ?? []) {
    const erros = [];
    let resumo;
    try {
      resumo = resumir(dados, filtrar(dados, caso.filtro));
      comparar(noFormatoEsperado(resumo, erros), caso.esperado, caso.nome, erros);
    } catch (erro) {
      erros.push(`${caso.nome}: ${erro.stack ?? erro}`);
    }
    if (erros.length > 0) {
      falhas++;
      const mostrados = erros.slice(0, MAX_ERROS_POR_CASO);
      const resto = erros.length - mostrados.length;
      console.error(`FALHOU ${caso.nome}\n  ${mostrados.join('\n  ')}${resto > 0 ? `\n  (+${resto} diferenças)` : ''}`);
    } else {
      console.log(`ok     ${caso.nome} (${resumo.total} chamados)`);
    }
  }

  if (Array.isArray(esperado.fixos) && esperado.fixos.length > 0) {
    const erros = conferirFixos(dados, esperado.fixos);
    if (erros.length > 0) {
      falhas++;
      console.error(`FALHOU conferências fixas\n  ${erros.join('\n  ')}`);
    } else {
      console.log(`ok     conferências fixas (${esperado.fixos.length} números)`);
    }
  }

  const total = (esperado.casos ?? []).length + (esperado.fixos?.length ? 1 : 0);
  if (total === 0) {
    console.error('nenhum caso para conferir no JSON de valores esperados');
    return 1;
  }
  console.log(`${total - falhas} de ${total} conferências passaram`);
  return falhas > 0 ? 1 : 0;
}

process.exitCode = principal(process.argv.slice(2));
