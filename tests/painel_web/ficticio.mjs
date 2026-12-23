// Dados fictícios para os testes do núcleo do painel. Nada aqui vem da base real.

export const DIMENSOES = Object.freeze({
  versao: 1,
  meses: ['2024-11', '2024-12', '2025-01', '2025-02'],
  mes_parcial: '2025-02',
  periodo: { inicio: '2024-11-01', fim: '2025-02-10' },
  bairros: [
    { nome: 'Bairro A', rpa: 1 },
    { nome: 'Bairro B', rpa: 2 },
    { nome: 'Bairro C', rpa: null },
  ],
  rpas: [1, 2],
  grupos: [
    { nome: 'Iluminação pública', original: 'ILUMINACAO PUBLICA' },
    { nome: 'Drenagem', original: 'DRENAGEM' },
    { nome: 'Poda', original: 'PODA' },
  ],
  situacoes: [
    { nome: 'Cadastrada', atendida: false, ordem: 1 },
    { nome: 'Atendida', atendida: true, ordem: 7 },
  ],
});

// [mes, bairro, grupo, situacao, dias (null = sem data)]
export const LINHAS = Object.freeze([
  [0, 0, 0, 1, 0],
  [0, 0, 0, 1, 2],
  [0, 1, 1, 0, null],
  [0, 1, 0, 1, 5],
  [2, 2, 2, 1, 100],
  [2, 0, 1, 1, null],
  [3, 1, 0, 1, 10],
  [3, 2, 1, 0, 3],
]);

/** Monta um chamados.bin no layout da versão 1. As opções servem para estragar o arquivo. */
export function montarBin(linhas, { magic = 'R156', versao = 1, n = linhas.length, extra = 0 } = {}) {
  const total = linhas.length;
  const buffer = new ArrayBuffer(16 + 6 * total + extra);
  const bytes = new Uint8Array(buffer);
  const visao = new DataView(buffer);
  for (let i = 0; i < 4; i++) bytes[i] = magic.charCodeAt(i);
  bytes[4] = versao;
  visao.setUint32(6, n, true);
  linhas.forEach(([mes, bairro, grupo, situacao, dias], i) => {
    bytes[16 + i] = mes;
    bytes[16 + total + i] = bairro;
    bytes[16 + 2 * total + i] = grupo;
    bytes[16 + 3 * total + i] = situacao;
    visao.setUint16(16 + 4 * total + 2 * i, dias ?? 0xffff, true);
  });
  return buffer;
}
