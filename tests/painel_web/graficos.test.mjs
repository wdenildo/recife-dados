import assert from 'node:assert/strict';
import { test } from 'node:test';

import { escalaBonita, passoRotulos } from '../../site/js/graficos.js';

test('escala com teto redondo que cobre o máximo', () => {
  assert.deepEqual(escalaBonita(12345, 5), [0, 2500, 5000, 7500, 10000, 12500]);
  assert.deepEqual(escalaBonita(10000, 5), [0, 2000, 4000, 6000, 8000, 10000]);
  assert.deepEqual(escalaBonita(9100, 4), [0, 2500, 5000, 7500, 10000]);
  for (const maximo of [1, 7, 99, 1234, 8765, 121577]) {
    const marcas = escalaBonita(maximo, 4);
    assert.equal(marcas[0], 0);
    assert.ok(marcas.at(-1) >= maximo, `${maximo}: ${marcas}`);
    assert.ok(marcas.length >= 2 && marcas.length <= 9, `${maximo}: ${marcas}`);
  }
});

test('contagens pequenas não geram marca fracionária', () => {
  assert.deepEqual(escalaBonita(1, 5), [0, 1]);
  assert.deepEqual(escalaBonita(3, 4), [0, 1, 2, 3]);
  for (const maximo of [2, 5, 11, 23]) {
    for (const marca of escalaBonita(maximo, 4)) assert.ok(Number.isInteger(marca), `${maximo}: ${marca}`);
  }
});

test('escala com máximo zero, negativo ou inválido', () => {
  for (const v of [0, -5, Number.NaN, Infinity, null, undefined, '10']) assert.deepEqual(escalaBonita(v), [0, 1]);
});

test('escala fracionária quando pedida', () => {
  assert.deepEqual(escalaBonita(1, 5, false), [0, 0.2, 0.4, 0.6, 0.8, 1]);
});

test('rótulos do eixo x pulam meses quando a barra é estreita', () => {
  assert.equal(passoRotulos(40, 32), 1);
  assert.equal(passoRotulos(20, 32), 2);
  assert.equal(passoRotulos(11, 32), 3);
  assert.equal(passoRotulos(6, 32), 6);
  assert.equal(passoRotulos(2, 32), 12);
  assert.equal(passoRotulos(0, 32), 12);
});
