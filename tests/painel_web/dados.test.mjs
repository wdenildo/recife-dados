import assert from 'node:assert/strict';
import { describe, test } from 'node:test';

import {
  DIAS_NULO,
  ErroDados,
  decodificar,
  filtrar,
  mediana,
  quantilCont,
  quantilHistograma,
  resumir,
} from '../../site/js/dados.js';
import { DIMENSOES, LINHAS, montarBin } from './ficticio.mjs';

const dados = () => decodificar(montarBin(LINHAS), DIMENSOES);
const perto = (obtido, esperado) =>
  assert.ok(Math.abs(obtido - esperado) <= 1e-12 * Math.max(1, Math.abs(esperado)), `${obtido} != ${esperado}`);

describe('decodificar', () => {
  test('lê cabeçalho e colunas', () => {
    const d = dados();
    assert.equal(d.n, 8);
    assert.deepEqual([...d.mes], [0, 0, 0, 0, 2, 2, 3, 3]);
    assert.deepEqual([...d.bairro], [0, 0, 1, 1, 2, 0, 1, 2]);
    assert.deepEqual([...d.grupo], [0, 0, 1, 0, 2, 1, 0, 1]);
    assert.deepEqual([...d.situacao], [1, 1, 0, 1, 1, 1, 1, 0]);
    assert.deepEqual([...d.dias], [0, 2, DIAS_NULO, 5, 100, DIAS_NULO, 10, 3]);
    assert.ok(d.dias instanceof Uint16Array);
    assert.equal(d.maxDias, 100);
    assert.deepEqual(d.rpaDoBairro, [1, 2, null]);
    assert.equal(d.dimensoes, DIMENSOES);
  });

  test('aceita Buffer/Uint8Array em posição desalinhada', () => {
    const original = new Uint8Array(montarBin(LINHAS));
    const maior = new Uint8Array(original.length + 3);
    maior.set(original, 3);
    const d = decodificar(maior.subarray(3), DIMENSOES);
    assert.deepEqual([...d.dias], [...dados().dias]);
  });

  test('arquivo sem linhas é válido', () => {
    const d = decodificar(montarBin([]), DIMENSOES);
    assert.equal(d.n, 0);
    const r = resumir(d, filtrar(d, {}));
    assert.equal(r.total, 0);
    assert.equal(r.pctAtendidos, null);
    assert.equal(r.tempo.mediana, null);
  });

  test('entrada vazia', () => {
    assert.throws(() => decodificar(new ArrayBuffer(0), DIMENSOES), /menor que o cabeçalho/);
  });

  test('assinatura errada', () => {
    assert.throws(() => decodificar(montarBin(LINHAS, { magic: 'XXXX' }), DIMENSOES), ErroDados);
    assert.throws(() => decodificar(montarBin(LINHAS, { magic: 'XXXX' }), DIMENSOES), /assinatura/);
  });

  test('versão desconhecida', () => {
    assert.throws(() => decodificar(montarBin(LINHAS, { versao: 2 }), DIMENSOES), /versão do arquivo/);
  });

  test('N diferente do tamanho', () => {
    assert.throws(() => decodificar(montarBin(LINHAS, { n: 9 }), DIMENSOES), /tamanho não bate/);
    assert.throws(() => decodificar(montarBin(LINHAS, { extra: 1 }), DIMENSOES), /tamanho não bate/);
  });

  test('índice fora das dimensões', () => {
    const ruim = [...LINHAS, [0, 5, 0, 0, 1]];
    assert.throws(() => decodificar(montarBin(ruim), DIMENSOES), /índice de bairro/);
  });

  test('dimensões inválidas', () => {
    assert.throws(() => decodificar(montarBin(LINHAS), null), ErroDados);
    assert.throws(() => decodificar(montarBin(LINHAS), { ...DIMENSOES, meses: undefined }), /meses/);
    assert.throws(() => decodificar(montarBin(LINHAS), { ...DIMENSOES, versao: 9 }), /versão das dimensões/);
    assert.throws(() => decodificar(montarBin(LINHAS), { ...DIMENSOES, meses: ['2024/11'] }), /AAAA-MM/);
  });

  test('tipo de entrada inválido', () => {
    assert.throws(() => decodificar('R156', DIMENSOES), TypeError);
    assert.throws(() => decodificar(undefined, DIMENSOES), TypeError);
  });
});

describe('filtrar', () => {
  const indices = (filtro) => [...filtrar(dados(), filtro).indices];

  test('sem filtro seleciona tudo', () => {
    assert.deepEqual(indices({}), [0, 1, 2, 3, 4, 5, 6, 7]);
    assert.deepEqual(indices(undefined), [0, 1, 2, 3, 4, 5, 6, 7]);
    assert.deepEqual(indices({ mesInicio: null, mesFim: null, rpas: [], bairros: [], grupos: [] }), [
      0, 1, 2, 3, 4, 5, 6, 7,
    ]);
  });

  test('período', () => {
    const sel = filtrar(dados(), { mesInicio: 2, mesFim: 3 });
    assert.deepEqual([...sel.indices], [4, 5, 6, 7]);
    assert.equal(sel.mesInicio, 2);
    assert.equal(sel.mesFim, 3);
  });

  test('período invertido não seleciona nada', () => {
    assert.deepEqual(indices({ mesInicio: 3, mesFim: 1 }), []);
  });

  test('RPA: bairro sem RPA fica de fora', () => {
    assert.deepEqual(indices({ rpas: [1] }), [0, 1, 5]);
    assert.deepEqual(indices({ rpas: [1, 2] }), [0, 1, 2, 3, 5, 6]);
    assert.deepEqual(indices({ rpas: [6] }), []);
  });

  test('bairro sem RPA entra quando não há filtro de RPA', () => {
    assert.deepEqual(indices({ bairros: [2] }), [4, 7]);
    assert.deepEqual(indices({ bairros: [2], rpas: [1] }), []);
  });

  test('grupos', () => {
    assert.deepEqual(indices({ grupos: [1] }), [2, 5, 7]);
    assert.deepEqual(indices({ grupos: [1, 2] }), [2, 4, 5, 7]);
  });

  test('combinação de tudo', () => {
    assert.deepEqual(indices({ mesInicio: 0, mesFim: 2, rpas: [2], grupos: [0] }), [3]);
    assert.deepEqual(indices({ mesInicio: 0, mesFim: 3, bairros: [0, 1], rpas: [2], grupos: [0, 1] }), [2, 3, 6]);
  });

  test('filtro inválido', () => {
    const d = dados();
    assert.throws(() => filtrar(d, { mesInicio: 9 }), RangeError);
    assert.throws(() => filtrar(d, { mesFim: -1 }), RangeError);
    assert.throws(() => filtrar(d, { mesInicio: 1.5 }), RangeError);
    assert.throws(() => filtrar(d, { bairros: 'Bairro A' }), TypeError);
    assert.throws(() => filtrar(d, { rpas: ['1'] }), TypeError);
    assert.throws(() => filtrar(d, { grupos: [7] }), RangeError);
    assert.throws(() => filtrar(d, 5), TypeError);
    assert.throws(() => filtrar({}, {}), TypeError);
  });
});

describe('resumir', () => {
  test('totais e percentuais sem filtro', () => {
    const r = resumir(dados(), filtrar(dados(), {}));
    assert.equal(r.total, 8);
    assert.equal(r.atendidos, 6);
    assert.equal(r.emAberto, 2);
    assert.equal(r.pctAtendidos, 75);
    assert.equal(r.pctEmAberto, 25);
  });

  test('aceita a seleção como lista simples ou nula', () => {
    const d = dados();
    assert.equal(resumir(d).total, 8);
    assert.equal(resumir(d, [0, 1]).total, 2);
    assert.equal(resumir(d, new Uint32Array([2])).emAberto, 1);
    assert.throws(() => resumir(d, [99]), RangeError);
    assert.throws(() => resumir(d, 'tudo'), TypeError);
  });

  test('por grupo e destaques', () => {
    const r = resumir(dados());
    assert.deepEqual(
      r.porGrupo.map((g) => [g.grupo, g.total, g.atendidos, g.emAberto]),
      [
        ['Iluminação pública', 4, 4, 0],
        ['Drenagem', 3, 1, 2],
        ['Poda', 1, 1, 0],
      ],
    );
    assert.equal(r.destaques.iluminacao.total, 4);
    assert.equal(r.destaques.iluminacao.pctDoTotal, 50);
    assert.equal(r.destaques.iluminacao.pctAtendidos, 100);
    perto(r.destaques.drenagem.pctEmAberto, 200 / 3);
    assert.equal(r.destaques.semIluminacao.total, 4);
    assert.equal(r.destaques.semIluminacao.pctAtendidos, 50);
  });

  test('por mês inclui meses sem chamado e marca o parcial', () => {
    const r = resumir(dados());
    assert.deepEqual(
      r.porMes.map((m) => [m.mes, m.total, m.atendidos, m.emAberto, m.parcial]),
      [
        ['2024-11', 4, 3, 1, false],
        ['2024-12', 0, 0, 0, false],
        ['2025-01', 2, 2, 0, false],
        ['2025-02', 2, 1, 1, true],
      ],
    );
  });

  test('por bairro e por RPA', () => {
    const r = resumir(dados());
    assert.deepEqual(
      r.porBairro.map((b) => [b.bairro, b.rpa, b.total, b.atendidos]),
      [
        ['Bairro A', 1, 3, 3],
        ['Bairro B', 2, 3, 2],
        ['Bairro C', null, 2, 1],
      ],
    );
    assert.deepEqual(
      r.porRpa.map((x) => [x.rpa, x.total, x.atendidos]),
      [
        [1, 3, 3],
        [2, 3, 2],
        [null, 2, 1],
      ],
    );
  });

  test('por ano recalcula a mediana a partir dos registros', () => {
    const r = resumir(dados());
    assert.equal(r.porAno.length, 2);
    const [a2024, a2025] = r.porAno;
    assert.deepEqual([a2024.ano, a2024.total, a2024.atendidos, a2024.diasMediana], [2024, 4, 3, 2]);
    perto(a2024.diasMedia, 7 / 3);
    assert.equal(a2024.parcial, true);
    // dois valores (10 e 100): média dos centrais, não média de medianas mensais
    assert.deepEqual([a2025.ano, a2025.total, a2025.diasMediana, a2025.diasMedia], [2025, 4, 55, 55]);
    assert.equal(a2025.parcial, true);
  });

  test('tempo até a última situação só nos atendidos com dias', () => {
    const t = resumir(dados()).tempo;
    assert.equal(t.n, 5);
    perto(t.media, 23.4);
    assert.equal(t.mediana, 5);
    assert.equal(t.p75, 10);
    perto(t.p90, 64);
    assert.equal(t.maximo, 100);
    assert.equal(t.pctAte3Dias, 40);
    assert.deepEqual(
      t.faixas.map((f) => [f.faixa, f.total]),
      [
        ['0 dia', 1],
        ['1 a 3 dias', 1],
        ['4 a 7 dias', 1],
        ['8 a 30 dias', 1],
        ['31 a 90 dias', 0],
        ['91 dias ou mais', 1],
      ],
    );
    assert.equal(t.faixas[0].pct, 20);
    perto(t.pctDiasAcima90, (100 / 117) * 100);
  });

  test('por situação traz todas as situações', () => {
    const r = resumir(dados(), filtrar(dados(), { grupos: [2] }));
    assert.deepEqual(
      r.porSituacao.map((s) => [s.situacao, s.total, s.pct]),
      [
        ['Cadastrada', 0, 0],
        ['Atendida', 1, 100],
      ],
    );
  });

  test('intervalo filtrado limita meses e anos', () => {
    const d = dados();
    const r = resumir(d, filtrar(d, { mesInicio: 2, mesFim: 3 }));
    assert.deepEqual(r.porMes.map((m) => m.mes), ['2025-01', '2025-02']);
    assert.deepEqual(r.porAno.map((a) => a.ano), [2025]);
    assert.equal(r.periodo.inicio, '2025-01');
    assert.equal(r.periodo.fim, '2025-02');
  });

  test('seleção vazia devolve zeros e nulos', () => {
    const d = dados();
    const r = resumir(d, filtrar(d, { mesInicio: 1, mesFim: 1 }));
    assert.equal(r.total, 0);
    assert.equal(r.pctAtendidos, null);
    assert.deepEqual(r.porGrupo, []);
    assert.deepEqual(r.porBairro, []);
    assert.deepEqual(r.porRpa, []);
    assert.deepEqual(r.porMes.map((m) => [m.mes, m.total]), [['2024-12', 0]]);
    assert.deepEqual(r.porAno.map((a) => [a.ano, a.total, a.diasMediana, a.diasMedia]), [[2024, 0, null, null]]);
    assert.equal(r.tempo.n, 0);
    assert.equal(r.tempo.media, null);
    assert.equal(r.tempo.p90, null);
    assert.equal(r.tempo.maximo, null);
    assert.equal(r.tempo.pctDiasAcima90, null);
    assert.equal(r.destaques.iluminacao.pctAtendidos, null);
    assert.equal(r.destaques.semIluminacao.pctAtendidos, null);

    const invertido = resumir(d, filtrar(d, { mesInicio: 3, mesFim: 0 }));
    assert.deepEqual(invertido.porMes, []);
    assert.deepEqual(invertido.porAno, []);
  });
});

describe('quantis no padrão do DuckDB', () => {
  test('mediana com contagem par e ímpar', () => {
    assert.equal(mediana([1, 2, 3, 4]), 2.5);
    assert.equal(mediana([3]), 3);
    assert.equal(mediana([1, 3, 8]), 3);
    assert.equal(mediana([]), null);
  });

  test('quantile_cont interpola entre vizinhos', () => {
    assert.equal(quantilCont([0, 2, 5, 10, 100], 0.75), 10);
    perto(quantilCont([0, 2, 5, 10, 100], 0.9), 64);
    perto(quantilCont([1, 2], 0.9), 1.9);
    assert.equal(quantilCont([7, 9], 0), 7);
    assert.equal(quantilCont([7, 9], 1), 9);
    assert.throws(() => quantilCont([1], 1.5), RangeError);
    assert.throws(() => quantilCont([1], Number.NaN), RangeError);
  });

  test('versão por histograma bate com a versão por lista', () => {
    let semente = 12345;
    const aleatorio = () => {
      semente = (semente * 48271) % 2147483647;
      return semente / 2147483647;
    };
    for (const tamanho of [1, 2, 3, 10, 101, 1000]) {
      const valores = Array.from({ length: tamanho }, () => Math.floor(aleatorio() * aleatorio() * 400));
      const ordenados = [...valores].sort((a, b) => a - b);
      const hist = new Uint32Array(400);
      for (const v of valores) hist[v]++;
      for (const q of [0, 0.25, 0.5, 0.75, 0.9, 1]) {
        assert.equal(quantilHistograma(hist, tamanho, q), quantilCont(ordenados, q), `n=${tamanho} q=${q}`);
      }
    }
  });
});
