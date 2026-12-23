import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { describe, test } from 'node:test';

import {
  alternarAno,
  alternarBairro,
  alternarGrupo,
  alternarMes,
  alternarRpa,
  anoSelecionado,
  anosDisponiveis,
  criarCatalogo,
  definirPeriodo,
  escreverEstado,
  estadoInicial,
  etiquetas,
  lerEstado,
  mesSelecionado,
  mesesDoAno,
  normalizar,
  paraFiltro,
  removerEtiqueta,
  semCampos,
  slug,
  temFiltro,
  textoPeriodo,
} from '../../site/js/estado.js';
import { decodificar, filtrar } from '../../site/js/dados.js';
import { DIMENSOES, LINHAS, montarBin } from './ficticio.mjs';

const cat = criarCatalogo(DIMENSOES);
// meses: 0 = 2024-11, 1 = 2024-12, 2 = 2025-01, 3 = 2025-02
// bairros: 0 = Bairro A (RPA 1), 1 = Bairro B (RPA 2), 2 = Bairro C (sem RPA)
// grupos: 0 = Iluminação pública, 1 = Drenagem, 2 = Poda

describe('slug', () => {
  test('tira acento, caixa e pontuação', () => {
    assert.equal(slug('Boa Viagem'), 'boa-viagem');
    assert.equal(slug('Alto do Mandu / Sítio Grande'), 'alto-do-mandu-sitio-grande');
    assert.equal(slug('Iluminação pública'), 'iluminacao-publica');
    assert.equal(slug('  Água Fria  '), 'agua-fria');
  });

  test('entrada vazia ou ausente vira texto vazio', () => {
    assert.equal(slug(''), '');
    assert.equal(slug(null), '');
    assert.equal(slug(undefined), '');
    assert.equal(slug('///'), '');
  });

  test('nomes que dariam o mesmo slug ficam distintos no catálogo', () => {
    const c = criarCatalogo({
      meses: ['2025-01'],
      bairros: [
        { nome: 'São José', rpa: 1 },
        { nome: 'Sao Jose', rpa: 1 },
        { nome: '', rpa: 1 },
      ],
      grupos: [],
    });
    assert.deepEqual(c.slugBairro, ['sao-jose', 'sao-jose-2', 'item-3']);
  });
});

describe('criarCatalogo', () => {
  test('recusa dimensões inválidas', () => {
    assert.throws(() => criarCatalogo(null), TypeError);
    assert.throws(() => criarCatalogo({}), TypeError);
    assert.throws(() => criarCatalogo([]), TypeError);
  });

  test('deduz as RPAs dos bairros quando a lista não vem', () => {
    const c = criarCatalogo({ meses: [], bairros: [{ nome: 'X', rpa: 4 }, { nome: 'Y', rpa: 2 }] });
    assert.deepEqual(c.rpas, [2, 4]);
    assert.equal(c.ultimoMes, -1);
    assert.deepEqual(lerEstado('de=2025-01&rpa=2', c), { ...estadoInicial(), rpas: [2] });
  });
});

describe('lerEstado', () => {
  test('query vazia ou ausente dá estado sem filtro', () => {
    for (const q of ['', '?', null, undefined, new URLSearchParams()]) {
      const e = lerEstado(q, cat);
      assert.deepEqual(e, estadoInicial());
      assert.equal(temFiltro(e), false);
    }
  });

  test('lê todos os parâmetros', () => {
    const e = lerEstado('?de=2024-12&ate=2025-01&rpa=1&bairro=bairro-a&grupo=drenagem,poda', cat);
    assert.deepEqual(e, { de: 1, ate: 2, rpas: [1], bairro: 0, grupos: [1, 2] });
    assert.equal(temFiltro(e), true);
  });

  test('aceita lista por vírgula ou parâmetro repetido, sem duplicar', () => {
    assert.deepEqual(lerEstado('rpa=2,1&rpa=1', cat).rpas, [1, 2]);
    assert.deepEqual(lerEstado('grupo=poda&grupo=drenagem&grupo=poda', cat).grupos, [1, 2]);
    assert.deepEqual(lerEstado('rpa=RPA-2', cat).rpas, [2]);
  });

  test('ignora valores inválidos sem quebrar', () => {
    const e = lerEstado(
      'de=2023-01&ate=abc&rpa=9,x,-1&bairro=nao-existe&grupo=foo,%E2%9C%93&outro=1',
      cat,
    );
    assert.deepEqual(e, estadoInicial());
  });

  test('aceita maiúsculas e espaços nos valores', () => {
    assert.deepEqual(lerEstado('bairro=%20Bairro-B%20&grupo=DRENAGEM', cat), {
      ...estadoInicial(),
      bairro: 1,
      grupos: [1],
    });
  });

  test('início depois do fim troca de lugar', () => {
    const e = lerEstado('de=2025-01&ate=2024-12', cat);
    assert.deepEqual([e.de, e.ate], [1, 2]);
  });

  test('início no primeiro mês e fim no último viram sem limite', () => {
    assert.deepEqual(lerEstado('de=2024-11&ate=2025-02', cat), estadoInicial());
  });

  test('bairro fora da RPA escolhida sai do filtro', () => {
    const e = lerEstado('rpa=2&bairro=bairro-a', cat);
    assert.deepEqual(e.rpas, [2]);
    assert.equal(e.bairro, null);
  });

  test('só o primeiro bairro válido vale', () => {
    assert.equal(lerEstado('bairro=x,bairro-b,bairro-a', cat).bairro, 1);
  });
});

describe('escreverEstado', () => {
  test('sem filtro devolve texto vazio', () => {
    assert.equal(escreverEstado(estadoInicial(), cat), '');
  });

  test('ida e volta preserva o estado', () => {
    const e = { de: 1, ate: 2, rpas: [1, 2], bairro: 1, grupos: [0, 2] };
    const q = escreverEstado(e, cat);
    assert.equal(q, 'de=2024-12&ate=2025-01&rpa=1,2&bairro=bairro-b&grupo=iluminacao-publica,poda');
    assert.deepEqual(lerEstado(q, cat), e);
  });

  test('normaliza antes de escrever', () => {
    assert.equal(escreverEstado({ de: 3, ate: 0, rpas: [2, 2], grupos: [9] }, cat), 'rpa=2');
  });
});

describe('normalizar', () => {
  test('descarta índices fora das dimensões e tipos errados', () => {
    const e = normalizar({ de: -1, ate: 99, rpas: [1, '2', 7], bairro: 3, grupos: [1.5, -1, 0] }, cat);
    assert.deepEqual(e, { ...estadoInicial(), rpas: [1], grupos: [0] });
  });

  test('aceita estado ausente', () => {
    assert.deepEqual(normalizar(undefined, cat), estadoInicial());
  });
});

describe('alternâncias dos cliques', () => {
  test('RPA e grupo entram e saem', () => {
    let e = alternarRpa(estadoInicial(), 2, cat);
    assert.deepEqual(e.rpas, [2]);
    e = alternarRpa(e, 1, cat);
    assert.deepEqual(e.rpas, [1, 2]);
    e = alternarRpa(e, 2, cat);
    assert.deepEqual(e.rpas, [1]);
    e = alternarGrupo(e, 1, cat);
    assert.deepEqual(e.grupos, [1]);
    assert.deepEqual(alternarGrupo(e, 1, cat).grupos, []);
  });

  test('bairro: escolher, trocar e desfazer', () => {
    let e = alternarBairro(estadoInicial(), 0, cat);
    assert.equal(e.bairro, 0);
    e = alternarBairro(e, 1, cat);
    assert.equal(e.bairro, 1);
    assert.equal(alternarBairro(e, 1, cat).bairro, null);
  });

  test('tirar a RPA do bairro escolhido limpa o bairro', () => {
    let e = alternarRpa(estadoInicial(), 1, cat);
    e = alternarBairro(e, 0, cat);
    assert.equal(e.bairro, 0);
    e = alternarRpa(alternarRpa(e, 2, cat), 1, cat);
    assert.deepEqual(e.rpas, [2]);
    assert.equal(e.bairro, null);
  });

  test('mês: vira período de um mês e o segundo clique desfaz', () => {
    let e = alternarMes(estadoInicial(), 2, cat);
    assert.deepEqual([e.de, e.ate], [2, 2]);
    assert.equal(mesSelecionado(e, cat), 2);
    e = alternarMes(e, 2, cat);
    assert.deepEqual([e.de, e.ate], [null, null]);
    assert.equal(mesSelecionado(e, cat), null);
  });

  test('mês nas pontas continua sendo filtro de um mês', () => {
    const e = alternarMes(estadoInicial(), 0, cat);
    assert.deepEqual([e.de, e.ate], [null, 0]);
    assert.equal(mesSelecionado(e, cat), 0);
    assert.equal(textoPeriodo(e, cat), 'nov/2024');
  });

  test('ano: período do ano e o segundo clique desfaz', () => {
    assert.deepEqual(anosDisponiveis(cat), [2024, 2025]);
    assert.deepEqual(mesesDoAno(2024, cat), { inicio: 0, fim: 1 });
    assert.equal(mesesDoAno(2030, cat), null);
    let e = alternarAno(estadoInicial(), 2025, cat);
    assert.deepEqual([e.de, e.ate], [2, null]);
    assert.equal(anoSelecionado(e, cat), 2025);
    assert.equal(textoPeriodo(e, cat), '2025');
    e = alternarAno(e, 2025, cat);
    assert.equal(temFiltro(e), false);
    assert.deepEqual(alternarAno(estadoInicial(), 2030, cat), estadoInicial());
  });

  test('sem filtro de período não há ano nem mês selecionado', () => {
    assert.equal(anoSelecionado(estadoInicial(), cat), null);
    assert.equal(mesSelecionado(estadoInicial(), cat), null);
  });

  test('definirPeriodo normaliza o intervalo', () => {
    const e = definirPeriodo(estadoInicial(), 3, 1, cat);
    assert.deepEqual([e.de, e.ate], [1, null]);
    assert.equal(textoPeriodo(e, cat), 'dez/2024 a fev/2025');
  });
});

describe('etiquetas', () => {
  test('uma por filtro ativo, e cada uma remove o próprio filtro', () => {
    const e = { de: 1, ate: 2, rpas: [1], bairro: 0, grupos: [1] };
    const lista = etiquetas(e, cat);
    assert.deepEqual(
      lista.map((x) => x.texto),
      ['dez/2024 a jan/2025', 'RPA 1', 'Bairro A', 'Drenagem'],
    );
    let atual = e;
    for (const etiqueta of lista) atual = removerEtiqueta(atual, etiqueta, cat);
    assert.deepEqual(atual, estadoInicial());
  });

  test('sem filtro não há etiqueta; etiqueta desconhecida não muda nada', () => {
    assert.deepEqual(etiquetas(estadoInicial(), cat), []);
    const e = { ...estadoInicial(), rpas: [2] };
    assert.deepEqual(removerEtiqueta(e, { campo: 'x' }, cat), e);
    assert.deepEqual(removerEtiqueta(e, undefined, cat), e);
  });
});

describe('integração com filtrar()', () => {
  test('paraFiltro e semCampos produzem filtros que dados.js aceita', () => {
    const dados = decodificar(montarBin(LINHAS), DIMENSOES);
    const e = lerEstado('rpa=1&grupo=iluminacao-publica', cat);
    const sel = filtrar(dados, paraFiltro(e));
    const semGrupo = filtrar(dados, paraFiltro(semCampos(e, 'grupos')));
    const tudo = filtrar(dados, paraFiltro(semCampos(e, 'periodo', 'rpas', 'bairro', 'grupos')));
    assert.ok(sel.indices.length <= semGrupo.indices.length);
    assert.equal(tudo.indices.length, LINHAS.length);
    assert.throws(() => semCampos(e, 'outro'), RangeError);
  });
});

describe('dimensões reais do painel', () => {
  const real = JSON.parse(readFileSync(new URL('../../site/dados/dimensoes.json', import.meta.url), 'utf8'));
  const c = criarCatalogo(real);

  test('slugs únicos e sem sufixo de desempate', () => {
    assert.equal(new Set(c.slugBairro).size, real.bairros.length);
    assert.equal(new Set(c.slugGrupo).size, real.grupos.length);
    for (const s of [...c.slugBairro, ...c.slugGrupo]) assert.match(s, /^[a-z0-9]+(?:-[a-z0-9]+)*$/);
  });

  test('o link de exemplo abre filtrado', () => {
    const e = lerEstado('?de=2025-01&ate=2025-12&rpa=6&bairro=boa-viagem&grupo=drenagem', c);
    assert.equal(real.bairros[e.bairro].nome, 'Boa Viagem');
    assert.equal(real.grupos[e.grupos[0]].nome, 'Drenagem');
    assert.deepEqual(e.rpas, [6]);
    assert.equal(anoSelecionado(e, c), 2025);
  });
});
