import assert from 'node:assert/strict';
import { test } from 'node:test';

import { SEM_VALOR, formatarData, formatarDiaMes, formatarMil } from '../../site/js/formato.js';

test('data no formato brasileiro', () => {
  assert.equal(formatarData('2026-06-19'), '19/06/2026');
  assert.equal(formatarData('2024-01-01'), '01/01/2024');
  assert.equal(formatarDiaMes('2026-06-19'), '19/06');
});

test('data vazia, ausente ou inválida vira hífen', () => {
  for (const v of ['', null, undefined, '2026-13-01', '2026-00-10', '2026-06-00', '19/06/2026', '2026-6-19']) {
    assert.equal(formatarData(v), SEM_VALOR, String(v));
    assert.equal(formatarDiaMes(v), SEM_VALOR, String(v));
  }
});

test('contagem abreviada para rótulo curto', () => {
  assert.equal(formatarMil(0), '0');
  assert.equal(formatarMil(950), '950');
  assert.equal(formatarMil(8234), '8,2 mil');
  assert.equal(formatarMil(12000), '12 mil');
  assert.equal(formatarMil(12040), '12 mil');
  assert.equal(formatarMil(99960), '100 mil');
  assert.equal(formatarMil(121577), '122 mil');
});

test('contagem abreviada com valor inválido vira hífen', () => {
  for (const v of [null, undefined, Number.NaN, Infinity, '12']) assert.equal(formatarMil(v), SEM_VALOR);
});
