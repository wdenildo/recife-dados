/**
 * Formatação de números em pt-BR, sem depender do Intl do ambiente:
 * milhar com ponto, decimal com vírgula, percentual com uma casa (75,6%).
 */

/** Texto mostrado no lugar de um número ausente ou inválido (hífen simples). */
export const SEM_VALOR = '-';

const MESES_ABREV = ['jan', 'fev', 'mar', 'abr', 'mai', 'jun', 'jul', 'ago', 'set', 'out', 'nov', 'dez'];

function conferirCasas(casas) {
  if (!Number.isInteger(casas) || casas < 0 || casas > 10) {
    throw new RangeError(`número de casas decimais inválido: ${casas}`);
  }
}

/** 1234567.891 com 2 casas vira "1.234.567,89". null, undefined e NaN viram SEM_VALOR ("-"). */
export function formatarNumero(valor, casas = 0) {
  conferirCasas(casas);
  if (typeof valor !== 'number' || !Number.isFinite(valor)) return SEM_VALOR;
  const fixo = Math.abs(valor).toFixed(casas);
  const [inteiro, decimal] = fixo.split('.');
  const comMilhar = inteiro.replace(/\B(?=(\d{3})+(?!\d))/g, '.');
  const negativo = valor < 0 && Number(fixo) !== 0;
  return `${negativo ? '-' : ''}${comMilhar}${decimal ? `,${decimal}` : ''}`;
}

/** Inteiro com separador de milhar: 263411 vira "263.411". */
export function formatarInteiro(valor) {
  return formatarNumero(valor, 0);
}

/** Recebe o percentual de 0 a 100: 75.63 vira "75,6%". */
export function formatarPercentual(valor, casas = 1) {
  const texto = formatarNumero(valor, casas);
  return texto === SEM_VALOR ? texto : `${texto}%`;
}

/**
 * Como formatarPercentual, mas um valor acima de zero que arredondaria para
 * zero vira "menos de 0,1%" (com uma casa), para não parecer que não há nada.
 */
export function formatarPercentualPequeno(valor, casas = 1) {
  conferirCasas(casas);
  const menor = 10 ** -casas;
  if (typeof valor === 'number' && valor > 0 && valor < menor) {
    return `menos de ${formatarPercentual(menor, casas)}`;
  }
  return formatarPercentual(valor, casas);
}

/** 1 vira "1 dia", 20.14 com uma casa vira "20,1 dias". */
export function formatarDias(valor, casas = 0) {
  const texto = formatarNumero(valor, casas);
  if (texto === SEM_VALOR) return texto;
  return `${texto} ${texto === '1' ? 'dia' : 'dias'}`;
}

/** "2026-06" vira "jun/2026". */
export function formatarMes(anoMes) {
  const partes = /^(\d{4})-(\d{2})$/.exec(String(anoMes));
  const mes = partes ? Number(partes[2]) : 0;
  if (mes < 1 || mes > 12) return SEM_VALOR;
  return `${MESES_ABREV[mes - 1]}/${partes[1]}`;
}

/** "2026-06-19" vira "19/06/2026". Texto fora do formato vira SEM_VALOR. */
export function formatarData(data) {
  const partes = /^(\d{4})-(\d{2})-(\d{2})$/.exec(String(data));
  if (!partes) return SEM_VALOR;
  const mes = Number(partes[2]);
  const dia = Number(partes[3]);
  if (mes < 1 || mes > 12 || dia < 1 || dia > 31) return SEM_VALOR;
  return `${partes[3]}/${partes[2]}/${partes[1]}`;
}

/** "2026-06-19" vira "19/06". */
export function formatarDiaMes(data) {
  const texto = formatarData(data);
  return texto === SEM_VALOR ? texto : texto.slice(0, 5);
}

/** Rótulo curto de contagem para eixo e barra: 8234 vira "8,2 mil", 12000 vira "12 mil", 950 fica "950". */
export function formatarMil(valor) {
  if (typeof valor !== 'number' || !Number.isFinite(valor)) return SEM_VALOR;
  if (Math.abs(valor) < 1000) return formatarNumero(valor, 0);
  const mil = Math.round(valor / 100) / 10;
  const casas = Math.abs(mil) >= 100 || Number.isInteger(mil) ? 0 : 1;
  return `${formatarNumero(mil, casas)} mil`;
}
