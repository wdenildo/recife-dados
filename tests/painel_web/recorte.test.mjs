import assert from 'node:assert/strict';
import { readFileSync } from 'node:fs';
import { describe, test } from 'node:test';

import { decodificar, filtrar, resumir } from '../../site/js/dados.js';
import { alternarGrupo, criarCatalogo, estadoInicial, lerEstado, paraFiltro } from '../../site/js/estado.js';
import {
  bairrosDoGrafico,
  gruposDoGrafico,
  juntar,
  leituraBairros,
  leituraGrupos,
  leituraRpas,
  rpasDoGrafico,
  textoNBairros,
  textoNGrupos,
  textoNRpas,
} from '../../site/js/recorte.js';
import { DIMENSOES, LINHAS, montarBin } from './ficticio.mjs';

// meses: 0 = 2024-11, 1 = 2024-12, 2 = 2025-01, 3 = 2025-02
// bairros: 0 = Bairro A (RPA 1), 1 = Bairro B (RPA 2), 2 = Bairro C (sem RPA)
// grupos: 0 = Iluminação pública, 1 = Drenagem, 2 = Poda
const dados = decodificar(montarBin(LINHAS), DIMENSOES);
const cat = criarCatalogo(DIMENSOES);

function recorte(query) {
  const estado = lerEstado(query, cat);
  return { estado, r: resumir(dados, filtrar(dados, paraFiltro(estado))) };
}

/** Trechos de leitura viram uma frase só, com o destaque entre asteriscos. */
function frase(trechos) {
  return trechos.map((t) => (typeof t === 'string' ? t : `*${t.forte}*`)).join('');
}

describe('gráfico por grupo segue todos os filtros', () => {
  test('sem filtro mostra todos os grupos do recorte', () => {
    const { estado, r } = recorte('');
    const lista = gruposDoGrafico(r, estado, DIMENSOES);
    assert.deepEqual(
      lista.map((g) => [g.grupo, g.total]),
      [
        ['Iluminação pública', 4],
        ['Drenagem', 3],
        ['Poda', 1],
      ],
    );
    assert.equal(textoNGrupos(lista, r.total, false), 'n = 8 chamados em 3 grupos, ordenados pelo total');
  });

  test('com grupo escolhido mostra só ele, com os números do recorte e não os da base', () => {
    // Drenagem na base: 3 chamados, 1 atendido; a partir de jan/2025: 2 chamados, 1 atendido
    const { estado, r } = recorte('de=2025-01&grupo=drenagem');
    const lista = gruposDoGrafico(r, estado, DIMENSOES);
    assert.equal(lista.length, 1);
    assert.equal(lista[0].grupo, 'Drenagem');
    assert.equal(lista[0].total, 2);
    assert.equal(lista[0].atendidos, 1);
    assert.equal(lista[0].pctAtendidos, 50);
    // o n da seção é o do recorte
    assert.equal(r.total, 2);
    assert.equal(textoNGrupos(lista, r.total, true), 'n = 2 chamados no grupo escolhido');
  });

  test('RPA e bairro também mudam os números do grupo escolhido', () => {
    const { estado, r } = recorte('rpa=2&grupo=iluminacao-publica');
    const lista = gruposDoGrafico(r, estado, DIMENSOES);
    assert.deepEqual(
      lista.map((g) => [g.grupo, g.total, g.atendidos]),
      [['Iluminação pública', 2, 2]],
    );
    const b = recorte('bairro=bairro-a&grupo=iluminacao-publica');
    assert.equal(gruposDoGrafico(b.r, b.estado, DIMENSOES)[0].total, 2);
  });

  test('grupo escolhido sem chamado no recorte aparece com zero, depois dos outros', () => {
    const { estado, r } = recorte('rpa=1&grupo=poda,drenagem');
    const lista = gruposDoGrafico(r, estado, DIMENSOES);
    assert.deepEqual(
      lista.map((g) => [g.grupo, g.total, g.pctAtendidos]),
      [
        ['Drenagem', 1, 100],
        ['Poda', 0, null],
      ],
    );
    assert.equal(textoNGrupos(lista, r.total, true), 'n = 1 chamados nos 2 grupos escolhidos, ordenados pelo total');
  });

  test('clicar no grupo escolhido desfaz o filtro e os outros grupos voltam', () => {
    const { estado } = recorte('grupo=drenagem');
    const depois = alternarGrupo(estado, 1, cat);
    assert.deepEqual(depois.grupos, []);
    const r = resumir(dados, filtrar(dados, paraFiltro(depois)));
    assert.equal(gruposDoGrafico(r, depois, DIMENSOES).length, 3);
  });

  test('recorte vazio dá lista vazia sem filtro de grupo', () => {
    const r = resumir(dados, []);
    assert.deepEqual(gruposDoGrafico(r, estadoInicial(), DIMENSOES), []);
  });

  test('resumo ou estado inválidos dão erro claro', () => {
    assert.throws(() => gruposDoGrafico(null, estadoInicial(), DIMENSOES), TypeError);
    assert.throws(() => gruposDoGrafico({}, estadoInicial(), DIMENSOES), TypeError);
    assert.throws(() => gruposDoGrafico(resumir(dados), undefined, DIMENSOES), TypeError);
    assert.throws(() => rpasDoGrafico({ porGrupo: [] }, estadoInicial(), []), TypeError);
    assert.throws(() => bairrosDoGrafico(resumir(dados), { rpas: 'x', grupos: [] }, DIMENSOES), TypeError);
  });
});

describe('gráfico por RPA segue todos os filtros', () => {
  test('sem filtro de lugar mostra todas as RPAs do recorte, incluindo sem RPA', () => {
    const { estado, r } = recorte('');
    assert.deepEqual(
      rpasDoGrafico(r, estado, cat.rpaDoBairro).map((x) => [x.rpa, x.total]),
      [
        [1, 3],
        [2, 3],
        [null, 2],
      ],
    );
    assert.equal(textoNRpas([], r.total, estado), 'n = 8 chamados');
  });

  test('com RPA escolhida mostra só ela, sem as outras para comparação', () => {
    const { estado, r } = recorte('rpa=1&grupo=iluminacao-publica');
    const lista = rpasDoGrafico(r, estado, cat.rpaDoBairro);
    assert.deepEqual(
      lista.map((x) => [x.rpa, x.total]),
      [[1, 2]],
    );
    assert.equal(textoNRpas(lista, r.total, estado), 'n = 2 chamados na RPA escolhida');
  });

  test('RPA escolhida sem chamado no recorte aparece com zero', () => {
    const { estado, r } = recorte('rpa=1,2&grupo=poda');
    assert.equal(r.total, 0);
    assert.deepEqual(
      rpasDoGrafico(r, estado, cat.rpaDoBairro).map((x) => [x.rpa, x.total, x.pctAtendidos]),
      [
        [1, 0, null],
        [2, 0, null],
      ],
    );
    assert.equal(textoNRpas([], 0, estado), 'n = 0 chamados nas 2 RPAs escolhidas');
  });

  test('com bairro escolhido mostra só a RPA dele, com os números do bairro', () => {
    const { estado, r } = recorte('bairro=bairro-b');
    const lista = rpasDoGrafico(r, estado, cat.rpaDoBairro);
    assert.deepEqual(
      lista.map((x) => [x.rpa, x.total, x.atendidos]),
      [[2, 3, 2]],
    );
    assert.equal(textoNRpas(lista, r.total, estado), 'n = 3 chamados, só do bairro escolhido');
    // bairro e RPA juntos: continua só a RPA do bairro
    const junto = recorte('rpa=1,2&bairro=bairro-b');
    assert.deepEqual(
      rpasDoGrafico(junto.r, junto.estado, cat.rpaDoBairro).map((x) => x.rpa),
      [2],
    );
  });

  test('bairro sem RPA aparece como sem RPA', () => {
    const { estado, r } = recorte('bairro=bairro-c');
    assert.deepEqual(
      rpasDoGrafico(r, estado, cat.rpaDoBairro).map((x) => [x.rpa, x.total]),
      [[null, 2]],
    );
  });
});

describe('gráfico por bairro segue todos os filtros', () => {
  test('com bairro escolhido mostra só ele, com os números do recorte', () => {
    const { estado, r } = recorte('de=2025-01&bairro=bairro-a');
    const lista = bairrosDoGrafico(r, estado, DIMENSOES);
    assert.deepEqual(
      lista.map((b) => [b.bairro, b.total]),
      [['Bairro A', 1]],
    );
    assert.equal(textoNBairros(lista, r.total, true), 'n = 1 chamados no bairro escolhido');
  });

  test('bairro escolhido sem chamado no recorte aparece com zero', () => {
    const { estado, r } = recorte('bairro=bairro-c&grupo=iluminacao-publica');
    assert.deepEqual(bairrosDoGrafico(r, estado, DIMENSOES), [
      { indice: 2, bairro: 'Bairro C', rpa: null, total: 0, atendidos: 0, pctAtendidos: null },
    ]);
  });

  test('sem bairro escolhido mostra todos os bairros do recorte', () => {
    const { estado, r } = recorte('grupo=drenagem');
    const lista = bairrosDoGrafico(r, estado, DIMENSOES);
    assert.equal(lista.length, 3);
    assert.equal(textoNBairros(lista, r.total, false), 'n = 3 chamados em 3 bairros');
  });
});

describe('leituras abaixo dos gráficos', () => {
  const g = (grupo, total, atendidos) => ({
    grupo,
    total,
    atendidos,
    pctAtendidos: (100 * atendidos) / total,
    pctEmAberto: (100 * (total - atendidos)) / total,
  });
  const lista = [g('Alfa', 500, 450), g('Beta', 300, 150), g('Gama', 150, 120), g('Delta', 50, 10)];

  test('sem filtro de grupo: três maiores e faixa de atendidos', () => {
    assert.equal(
      frase(leituraGrupos(lista, 1000, false)),
      'Os três grupos com mais chamados (Alfa, Beta e Gama) somam 95,0% do recorte. ' +
        'Entre os grupos com pelo menos 100 chamados, a parcela atendida vai de *50,0%* (Beta) a *90,0%* (Alfa). ' +
        'A base não registra o motivo dessa diferença.',
    );
  });

  test('com filtro de grupo a frase fala dos grupos escolhidos e soma sobre o recorte', () => {
    const texto = frase(leituraGrupos(lista, 1000, true));
    assert.match(texto, /^Entre os grupos escolhidos, os três com mais chamados \(Alfa, Beta e Gama\) somam 95,0% do recorte\. /);
    assert.match(texto, /Entre os grupos escolhidos com pelo menos 100 chamados/);
  });

  test('um grupo escolhido: números dele no recorte', () => {
    assert.equal(
      frase(leituraGrupos([g('Semáforos', 80, 60)], 80, true)),
      '*Semáforos* tem 80 chamados neste recorte: *75,0%* atendidos e 25,0% em aberto.',
    );
  });

  test('entrada vazia ou recorte sem chamado não gera leitura', () => {
    assert.deepEqual(leituraGrupos([], 0, false), []);
    assert.deepEqual(leituraGrupos(lista, 0, false), []);
    assert.deepEqual(leituraGrupos(null, 10, false), []);
    assert.deepEqual(leituraRpas([], 0), []);
    assert.deepEqual(leituraBairros([], 0, false, 15), []);
  });

  test('RPA: uma só, várias e poucas para comparar', () => {
    const rpa = (n, total, atendidos) => ({ rpa: n, total, atendidos, pctAtendidos: (100 * atendidos) / total });
    assert.equal(frase(leituraRpas([rpa(6, 200, 150)], 200)), '*RPA 6*: 200 chamados neste recorte, 75,0% atendidos.');
    assert.equal(frase(leituraRpas([{ rpa: null, total: 4, pctAtendidos: 50 }], 4)), '*Sem RPA*: 4 chamados neste recorte, 50,0% atendidos.');
    assert.equal(
      frase(leituraRpas([rpa(1, 200, 100), rpa(2, 300, 240), { rpa: null, total: 500, pctAtendidos: 10 }], 1000)),
      'A parcela atendida vai de *50,0%* (RPA 1) a *80,0%* (RPA 2). A base não registra o motivo dessa diferença.',
    );
    assert.deepEqual(leituraRpas([rpa(1, 20, 10), rpa(2, 30, 15)], 50), []);
  });

  test('bairros: escolhido e lista longa', () => {
    const b = { bairro: 'Bairro A', total: 12, pctAtendidos: 50 };
    assert.equal(frase(leituraBairros([b], 12, true, 15)), '*Bairro A* tem 12 chamados neste recorte, com 50,0% atendidos.');
    const muitos = Array.from({ length: 4 }, (_, i) => ({ bairro: `B${i}`, total: 10 - i }));
    assert.equal(frase(leituraBairros(muitos, 34, false, 2)), 'Os 2 primeiros somam 55,9% dos chamados do recorte.');
    assert.deepEqual(leituraBairros(muitos, 34, false, 15), []);
  });

  test('juntar', () => {
    assert.equal(juntar([]), '');
    assert.equal(juntar(['a']), 'a');
    assert.equal(juntar(['a', 'b']), 'a e b');
    assert.equal(juntar(['a', 'b', 'c']), 'a, b e c');
  });
});

describe('dados reais do painel', () => {
  const dim = JSON.parse(readFileSync(new URL('../../site/dados/dimensoes.json', import.meta.url), 'utf8'));
  const bin = readFileSync(new URL('../../site/dados/chamados.bin', import.meta.url));
  const reais = decodificar(bin, dim);
  const c = criarCatalogo(dim);
  const base = resumir(reais);

  test('?grupo=semaforos mostra só Semáforos, com n do recorte', () => {
    const estado = lerEstado('?grupo=semaforos', c);
    const r = resumir(reais, filtrar(reais, paraFiltro(estado)));
    const lista = gruposDoGrafico(r, estado, dim);
    assert.deepEqual(
      lista.map((x) => x.grupo),
      ['Semáforos'],
    );
    assert.equal(lista[0].total, r.total);
    assert.ok(r.total < base.total);
    assert.match(textoNGrupos(lista, r.total, true), /no grupo escolhido$/);
  });

  test('grupo com período e RPA usa os números do recorte, não os da base', () => {
    const estado = lerEstado('?de=2025-01&ate=2025-12&rpa=6&grupo=iluminacao-publica,drenagem', c);
    const r = resumir(reais, filtrar(reais, paraFiltro(estado)));
    const lista = gruposDoGrafico(r, estado, dim);
    assert.deepEqual(new Set(lista.map((x) => x.grupo)), new Set(['Iluminação pública', 'Drenagem']));
    const naBase = new Map(base.porGrupo.map((x) => [x.indice, x.total]));
    for (const x of lista) assert.ok(x.total < naBase.get(x.indice), x.grupo);
    assert.equal(
      lista.reduce((s, x) => s + x.total, 0),
      r.total,
    );
    const rpas = rpasDoGrafico(r, estado, c.rpaDoBairro);
    assert.deepEqual(
      rpas.map((x) => [x.rpa, x.total]),
      [[6, r.total]],
    );
  });
});
