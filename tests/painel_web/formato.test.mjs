import assert from 'node:assert/strict';
import { test } from 'node:test';

import {
  SEM_VALOR,
  formatarDias,
  formatarInteiro,
  formatarMes,
  formatarNumero,
  formatarPercentual,
  formatarPercentualPequeno,
} from '../../site/js/formato.js';

test('milhar com ponto', () => {
  assert.equal(formatarInteiro(263411), '263.411');
  assert.equal(formatarInteiro(1234567), '1.234.567');
  assert.equal(formatarInteiro(999), '999');
  assert.equal(formatarInteiro(0), '0');
  assert.equal(formatarInteiro(-64182), '-64.182');
});

test('decimal com vírgula', () => {
  assert.equal(formatarNumero(20.1234, 1), '20,1');
  assert.equal(formatarNumero(1234.5, 2), '1.234,50');
  assert.equal(formatarNumero(3, 0), '3');
  assert.equal(formatarNumero(-0.04, 1), '0,0');
});

test('percentual com uma casa', () => {
  assert.equal(formatarPercentual(75.63), '75,6%');
  assert.equal(formatarPercentual(100), '100,0%');
  assert.equal(formatarPercentual(0), '0,0%');
  assert.equal(formatarPercentual(46.155, 0), '46%');
});

test('valor ausente ou inválido vira hífen simples', () => {
  assert.equal(SEM_VALOR, '-');
  assert.equal(formatarNumero(null), '-');
  assert.equal(formatarPercentual(undefined), '-');
  assert.equal(formatarDias(Number.NaN), '-');
  // número negativo continua com o sinal e não se confunde com o valor ausente
  assert.notEqual(formatarInteiro(-1), SEM_VALOR);
  for (const valor of [null, undefined, Number.NaN, Infinity, '12', {}]) {
    assert.equal(formatarNumero(valor), SEM_VALOR);
    assert.equal(formatarPercentual(valor), SEM_VALOR);
  }
  assert.throws(() => formatarNumero(1, -1), RangeError);
  assert.throws(() => formatarNumero(1, 1.5), RangeError);
});

test('percentual pequeno da base vira "menos de 0,1%"', () => {
  assert.equal(formatarPercentualPequeno(0.03), 'menos de 0,1%');
  assert.equal(formatarPercentualPequeno(0.0999), 'menos de 0,1%');
  assert.equal(formatarPercentualPequeno(0.1), '0,1%');
  assert.equal(formatarPercentualPequeno(75.63), '75,6%');
  assert.equal(formatarPercentualPequeno(0.4, 0), 'menos de 1%');
  // zero continua zero; ausente ou inválido continua hífen
  assert.equal(formatarPercentualPequeno(0), '0,0%');
  assert.equal(formatarPercentualPequeno(null), SEM_VALOR);
  assert.equal(formatarPercentualPequeno(Number.NaN), SEM_VALOR);
  assert.equal(formatarPercentualPequeno(-0.5), '-0,5%');
  assert.throws(() => formatarPercentualPequeno(1, -1), RangeError);
});

test('dias e meses', () => {
  assert.equal(formatarDias(1), '1 dia');
  assert.equal(formatarDias(3), '3 dias');
  assert.equal(formatarDias(20.14, 1), '20,1 dias');
  assert.equal(formatarDias(null), SEM_VALOR);
  assert.equal(formatarMes('2026-06'), 'jun/2026');
  assert.equal(formatarMes('2024-01'), 'jan/2024');
  assert.equal(formatarMes('2024-13'), SEM_VALOR);
  assert.equal(formatarMes(''), SEM_VALOR);
});
