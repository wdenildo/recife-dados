/**
 * Gráficos do painel, desenhados à mão em SVG e HTML.
 *
 * As funções de escala (escalaBonita, passoRotulos) são puras e testadas no Node;
 * as de desenho só tocam no DOM quando chamadas.
 */

import { formatarInteiro, formatarMes, formatarMil, formatarPercentual } from './formato.js';

const SVG_NS = 'http://www.w3.org/2000/svg';
let contadorIds = 0;

// ---------------------------------------------------------------------------
// Escalas

/**
 * Marcas do eixo de 0 até um teto "redondo" que cobre o máximo, com passo de
 * 1, 2, 2,5 ou 5 vezes uma potência de 10. Com inteiros = true o passo nunca
 * fica fracionário (contagens).
 */
export function escalaBonita(maximo, alvo = 5, inteiros = true) {
  if (!(typeof maximo === 'number' && maximo > 0 && Number.isFinite(maximo))) return [0, 1];
  const quantos = Math.max(1, Math.floor(alvo));
  const bruto = maximo / quantos;
  const magnitude = 10 ** Math.floor(Math.log10(bruto));
  const normal = bruto / magnitude;
  let fator = 10;
  if (normal <= 1) fator = 1;
  else if (normal <= 2) fator = 2;
  else if (normal <= 2.5) fator = 2.5;
  else if (normal <= 5) fator = 5;
  let passo = fator * magnitude;
  if (inteiros) passo = Math.max(1, Math.ceil(passo - 1e-9));
  const n = Math.ceil(maximo / passo - 1e-9);
  return Array.from({ length: n + 1 }, (_, i) => Math.round(i * passo * 1e6) / 1e6);
}

/** De quantos em quantos meses escrever o rótulo do eixo x para caber sem encavalar. */
export function passoRotulos(larguraPorMes, minimo = 32) {
  for (const k of [1, 2, 3, 6, 12]) if (larguraPorMes * k >= minimo) return k;
  return 12;
}

// ---------------------------------------------------------------------------
// DOM

function aplicar(no, props) {
  for (const [chave, valor] of Object.entries(props ?? {})) {
    if (valor === null || valor === undefined) continue;
    if (chave.startsWith('aria-') && typeof valor === 'boolean') no.setAttribute(chave, String(valor));
    else if (valor === false) continue;
    else if (chave === 'class') no.setAttribute('class', valor);
    else if (chave === 'texto') no.textContent = valor;
    else if (chave === 'estilo') for (const [p, v] of Object.entries(valor)) no.style.setProperty(p, v);
    else if (chave.startsWith('on') && typeof valor === 'function') no.addEventListener(chave.slice(2), valor);
    else no.setAttribute(chave, valor === true ? '' : String(valor));
  }
}

function anexar(no, filhos) {
  for (const f of [].concat(filhos ?? [])) {
    if (f === null || f === undefined || f === false) continue;
    no.append(typeof f === 'object' ? f : String(f));
  }
}

/** Cria um elemento HTML: h('p', { class: 'x', texto: 'oi' }). */
export function h(tag, props = {}, filhos = []) {
  const no = document.createElement(tag);
  aplicar(no, props);
  anexar(no, filhos);
  return no;
}

/** Cria um elemento SVG. */
export function s(tag, props = {}, filhos = []) {
  const no = document.createElementNS(SVG_NS, tag);
  aplicar(no, props);
  anexar(no, filhos);
  return no;
}

/**
 * Tabela simples. colunas = [{ titulo, numero }], linhas = [[célula, ...]].
 * Célula pode ser texto ou nó.
 */
export function tabela({ legenda, colunas, linhas }) {
  const cabeca = h('thead', {}, h('tr', {}, colunas.map((c) => h('th', { scope: 'col', class: c.numero ? 'num' : null, texto: c.titulo }))));
  const corpo = h(
    'tbody',
    {},
    linhas.map((linha) =>
      h(
        'tr',
        {},
        linha.map((celula, i) =>
          i === 0
            ? h('th', { scope: 'row' }, celula)
            : h('td', { class: colunas[i]?.numero ? 'num' : null }, celula),
        ),
      ),
    ),
  );
  return h('div', { class: 'tabela-rolagem' }, h('table', { class: 'tabela' }, [legenda ? h('caption', { texto: legenda }) : null, cabeca, corpo]));
}

/**
 * Navegação por setas num conjunto de itens (um só ponto de parada no Tab).
 * Enter e espaço ativam; o clique também.
 */
export function ativarSetas(itens, aoAtivar) {
  if (itens.length === 0) return;
  let atual = Math.max(
    0,
    itens.findIndex((n) => n.getAttribute('aria-pressed') === 'true'),
  );
  itens.forEach((no, i) => {
    no.setAttribute('tabindex', i === atual ? '0' : '-1');
    no.addEventListener('focus', () => {
      if (itens[atual] && itens[atual] !== no) itens[atual].setAttribute('tabindex', '-1');
      atual = i;
      no.setAttribute('tabindex', '0');
    });
    no.addEventListener('keydown', (ev) => {
      let destino = null;
      if (ev.key === 'ArrowRight' || ev.key === 'ArrowDown') destino = Math.min(itens.length - 1, i + 1);
      else if (ev.key === 'ArrowLeft' || ev.key === 'ArrowUp') destino = Math.max(0, i - 1);
      else if (ev.key === 'Home') destino = 0;
      else if (ev.key === 'End') destino = itens.length - 1;
      else if (ev.key === 'Enter' || ev.key === ' ') {
        ev.preventDefault();
        aoAtivar(i);
        return;
      }
      if (destino !== null) {
        ev.preventDefault();
        itens[destino].focus();
      }
    });
    no.addEventListener('click', () => aoAtivar(i));
  });
}

// ---------------------------------------------------------------------------
// Dica flutuante (só visual; o mesmo conteúdo está no aria-label e na tabela)

function criarDica(alvo) {
  const dica = h('div', { class: 'dica', 'aria-hidden': 'true', hidden: true });
  alvo.append(dica);
  return dica;
}

function mostrarDica(dica, alvo, linhas, x, y) {
  dica.replaceChildren(...linhas.map((l, i) => h(i === 0 ? 'strong' : 'span', { texto: l })));
  dica.hidden = false;
  const largura = alvo.clientWidth;
  const w = dica.offsetWidth;
  const esquerda = Math.min(Math.max(x - w / 2, 0), Math.max(0, largura - w));
  dica.style.left = `${esquerda}px`;
  dica.style.top = `${Math.max(0, y - dica.offsetHeight - 10)}px`;
}

// ---------------------------------------------------------------------------
// Barras mensais empilhadas (SVG desenhado na largura real do contêiner)

/**
 * meses: itens de resumir().porMes; selecionado: índice do mês filtrado ou null;
 * aoClicar(indiceDoMes).
 */
export function graficoMensal(alvo, { meses, selecionado = null, rotuloParcial = 'parcial', rotuloGrafico = '', aoClicar }) {
  alvo.replaceChildren();
  if (!meses || meses.length === 0) return;
  const largura = Math.max(280, Math.floor(alvo.clientWidth || 640));
  const estreito = largura < 560;
  const altura = estreito ? 240 : 300;
  const margem = { topo: 34, direita: 4, base: 44, esquerda: estreito ? 46 : 58 };
  const areaL = largura - margem.esquerda - margem.direita;
  const areaA = altura - margem.topo - margem.base;
  const maior = Math.max(...meses.map((m) => m.total));
  const marcas = escalaBonita(maior, estreito ? 4 : 5);
  const teto = marcas[marcas.length - 1];
  const y = (v) => margem.topo + areaA - (v / teto) * areaA;
  const passo = areaL / meses.length;
  const larguraBarra = Math.min(56, Math.max(3, passo * (passo > 20 ? 0.68 : 0.78)));
  const salto = passoRotulos(passo, estreito ? 30 : 36);
  const comValor = passo >= 42;
  const idHachura = `hachura-${++contadorIds}`;

  const svg = s('svg', {
    class: 'svg-grafico',
    width: largura,
    height: altura,
    viewBox: `0 0 ${largura} ${altura}`,
    role: 'group',
    'aria-label': rotuloGrafico,
  });
  svg.append(
    s(
      'defs',
      {},
      s('pattern', { id: idHachura, width: 6, height: 6, patternUnits: 'userSpaceOnUse', patternTransform: 'rotate(45)' }, [
        s('rect', { width: 2.4, height: 6, class: 'hachura-traco' }),
      ]),
    ),
  );

  const eixoY = s('g', { class: 'eixo', 'aria-hidden': 'true' });
  for (const marca of marcas) {
    const yy = Math.round(y(marca)) + 0.5;
    eixoY.append(
      s('line', { x1: margem.esquerda, x2: largura - margem.direita, y1: yy, y2: yy, class: marca === 0 ? 'linha-base' : 'linha-grade' }),
      s('text', { x: margem.esquerda - 8, y: yy, 'text-anchor': 'end', 'dominant-baseline': 'middle', class: 'rotulo-eixo', texto: formatarMil(marca) }),
    );
  }
  svg.append(eixoY);

  const eixoX = s('g', { class: 'eixo', 'aria-hidden': 'true' });
  const grupoBarras = s('g', { class: 'barras' });
  const dica = criarDica(alvo);
  const itens = [];
  const yRotuloMes = margem.topo + areaA + 17;

  meses.forEach((m, i) => {
    const cx = margem.esquerda + passo * (i + 0.5);
    const x = cx - larguraBarra / 2;
    const yTotal = y(m.total);
    const yAtendidos = y(m.atendidos);
    const yBase = y(0);
    const pct = m.total > 0 ? (100 * m.atendidos) / m.total : null;
    const nomeMes = formatarMes(m.mes);
    const ativo = selecionado === m.indice;
    const descricao =
      `${nomeMes}${m.parcial ? `, ${rotuloParcial}` : ''}: ${formatarInteiro(m.total)} chamados, ` +
      `${formatarInteiro(m.atendidos)} atendidos (${formatarPercentual(pct)}) e ${formatarInteiro(m.emAberto)} em aberto. ` +
      (ativo ? 'Filtro ativo; ative de novo para desfazer.' : 'Ative para filtrar este mês.');

    const g = s('g', {
      class: `barra-mes${ativo ? ' ativa' : ''}`,
      role: 'button',
      tabindex: -1,
      'aria-pressed': ativo,
      'aria-label': descricao,
      'data-chave': `mes-${m.indice}`,
    });
    g.append(s('rect', { class: 'alvo', x: cx - passo / 2, y: margem.topo - 6, width: passo, height: areaA + 6, rx: 4 }));
    if (m.atendidos > 0) {
      g.append(s('rect', { class: 'seg-atendido', x, y: yAtendidos, width: larguraBarra, height: Math.max(0, yBase - yAtendidos) }));
    }
    if (m.emAberto > 0) {
      g.append(s('rect', { class: 'seg-aberto', x, y: yTotal, width: larguraBarra, height: Math.max(0, yAtendidos - yTotal) }));
    }
    if (m.parcial && m.total > 0) {
      g.append(s('rect', { class: 'hachura', x, y: yTotal, width: larguraBarra, height: Math.max(0, yBase - yTotal), fill: `url(#${idHachura})` }));
    }
    if (comValor) {
      g.append(s('text', { class: 'rotulo-valor', x: cx, y: yTotal - 6, 'text-anchor': 'middle', 'aria-hidden': 'true', texto: formatarMil(m.total) }));
    }
    const linhasDica = [
      `${nomeMes}${m.parcial ? ` (${rotuloParcial})` : ''}`,
      `${formatarInteiro(m.total)} chamados`,
      `${formatarInteiro(m.atendidos)} atendidos (${formatarPercentual(pct)})`,
      `${formatarInteiro(m.emAberto)} em aberto`,
    ];
    const abrir = () => mostrarDica(dica, alvo, linhasDica, cx, yTotal);
    const fechar = () => {
      dica.hidden = true;
    };
    g.addEventListener('pointerenter', abrir);
    g.addEventListener('pointerleave', fechar);
    g.addEventListener('focus', abrir);
    g.addEventListener('blur', fechar);
    grupoBarras.append(g);
    itens.push(g);

    // eixo x: mês abreviado a cada "salto" meses; ano embaixo de janeiro e do primeiro mês
    const numeroMes = Number(m.mes.slice(5, 7));
    if ((numeroMes - 1) % salto === 0) {
      eixoX.append(s('text', { x: cx, y: yRotuloMes, 'text-anchor': 'middle', class: 'rotulo-eixo', texto: nomeMes.slice(0, 3) }));
    }
    const mesesAteJaneiro = 13 - numeroMes;
    const anoNoPrimeiro = i === 0 && numeroMes !== 1 && (i + mesesAteJaneiro >= meses.length || mesesAteJaneiro * passo >= 48);
    if (numeroMes === 1 || anoNoPrimeiro) {
      const noInicio = i === 0 && passo < 40;
      eixoX.append(
        s('text', {
          x: noInicio ? cx - larguraBarra / 2 : cx,
          y: yRotuloMes + 16,
          'text-anchor': noInicio ? 'start' : 'middle',
          class: 'rotulo-ano',
          texto: m.mes.slice(0, 4),
        }),
      );
    }

    if (m.parcial && m.total > 0) {
      const aDireita = cx > largura / 2;
      const xTexto = aDireita ? Math.min(cx + larguraBarra / 2, largura - 2) : cx - larguraBarra / 2;
      eixoX.append(
        s('text', { x: xTexto, y: 13, 'text-anchor': aDireita ? 'end' : 'start', class: 'anotacao', texto: rotuloParcial }),
        s('line', { x1: cx, x2: cx, y1: 18, y2: Math.max(19, yTotal - (comValor ? 20 : 4)), class: 'linha-anotacao' }),
      );
    }
  });

  svg.append(grupoBarras, eixoX);
  alvo.prepend(svg);
  ativarSetas(itens, (i) => aoClicar?.(meses[i].indice));
}

// ---------------------------------------------------------------------------
// Linhas de barras em HTML

function cabecalhoLinhas(classe, colunas) {
  return h(
    'div',
    { class: `cabeca-linhas ${classe}`, 'aria-hidden': 'true' },
    colunas.map(([area, texto]) => h('span', { class: `cl-${area}`, texto })),
  );
}

function linhaClicavel(it, classe, rotulo, rotuloAcao, conteudo) {
  const classes = [classe, it.pressionado ? 'pressionada' : '', it.apagado ? 'apagada' : '', it.destacado ? 'destacada' : '']
    .filter(Boolean)
    .join(' ');
  if (!it.aoClicar) return h('div', { class: `${classes} sem-acao` }, conteudo);
  return h(
    'button',
    {
      type: 'button',
      class: classes,
      'aria-pressed': Boolean(it.pressionado),
      'aria-label': `${rotulo} ${it.pressionado ? 'Filtro ativo; ative de novo para desfazer.' : rotuloAcao}`,
      'data-chave': it.chave,
      onclick: it.aoClicar,
    },
    conteudo,
  );
}

/**
 * Barras horizontais 100% empilhadas (atendidos e em aberto), uma por item.
 * itens = [{ chave, nome, detalhe, total, pctAtendidos, pctEmAberto, pressionado, apagado, aoClicar }]
 */
export function linhasEmpilhadas(alvo, { itens, rotuloNome, rotuloAcao }) {
  const lista = h('ul', { class: 'lista-linhas', role: 'list' });
  for (const it of itens) {
    const pa = it.pctAtendidos ?? 0;
    const pe = it.pctEmAberto ?? 0;
    const conteudo = [
      h('span', { class: 'ln-nome' }, [it.nome, it.detalhe ? h('span', { class: 'ln-detalhe', texto: it.detalhe }) : null]),
      h('span', { class: 'ln-pct' }, h('strong', { texto: formatarPercentual(it.pctAtendidos) })),
      h('span', { class: 'ln-total', texto: formatarInteiro(it.total) }),
      h('span', { class: 'ln-barra', 'aria-hidden': 'true' }, [
        h('span', { class: 'seg seg-atendido', estilo: { width: `${pa}%` } }),
        h('span', { class: 'seg seg-aberto', estilo: { width: `${pe}%` } }, pe >= 40 ? `${formatarPercentual(pe)} em aberto` : pe >= 14 ? formatarPercentual(pe) : null),
      ]),
    ];
    const rotulo =
      `${it.nome}${it.detalhe ? ` (${it.detalhe})` : ''}: ${formatarInteiro(it.total)} chamados, ` +
      `${formatarPercentual(it.pctAtendidos)} atendidos e ${formatarPercentual(it.pctEmAberto)} em aberto.`;
    lista.append(h('li', {}, linhaClicavel(it, 'linha linha-empilhada', rotulo, rotuloAcao, conteudo)));
  }
  alvo.replaceChildren(
    cabecalhoLinhas('cabeca-empilhada', [
      ['nome', rotuloNome],
      ['barra', 'Atendidos e em aberto'],
      ['pct', '% atendidos'],
      ['total', 'Chamados'],
    ]),
    lista,
  );
}

/**
 * Barras horizontais com comprimento proporcional ao total, divididas em
 * atendidos e em aberto. itens = [{ chave, posicao, nome, detalhe, total,
 * atendidos, pctAtendidos, pressionado, apagado, separado, aoClicar }]
 */
export function linhasProporcionais(alvo, { itens, maximo, rotuloNome, rotuloAcao }) {
  const lista = h('ul', { class: 'lista-linhas', role: 'list' });
  const teto = maximo > 0 ? maximo : 1;
  for (const it of itens) {
    const pa = it.pctAtendidos ?? 0;
    const conteudo = [
      h('span', { class: 'ln-pos', texto: `${it.posicao}º` }),
      h('span', { class: 'ln-nome' }, [it.nome, it.detalhe ? h('span', { class: 'ln-detalhe', texto: it.detalhe }) : null]),
      h('span', { class: 'ln-pct' }, h('strong', { texto: formatarPercentual(it.pctAtendidos) })),
      h('span', { class: 'ln-trilho', 'aria-hidden': 'true' }, [
        h('span', { class: 'ln-barra', estilo: { '--p': String(Math.min(1, it.total / teto)) } }, [
          h('span', { class: 'seg seg-atendido', estilo: { width: `${pa}%` } }),
          h('span', { class: 'seg seg-aberto', estilo: { width: `${100 - pa}%` } }),
        ]),
        h('span', { class: 'ln-valor', texto: formatarInteiro(it.total) }),
      ]),
    ];
    const rotulo =
      `${it.posicao}º, ${it.nome}${it.detalhe ? ` (${it.detalhe})` : ''}: ${formatarInteiro(it.total)} chamados, ` +
      `${formatarPercentual(it.pctAtendidos)} atendidos.`;
    lista.append(
      h('li', { class: it.separado ? 'separada' : null }, linhaClicavel(it, 'linha linha-proporcional', rotulo, rotuloAcao, conteudo)),
    );
  }
  alvo.replaceChildren(
    cabecalhoLinhas('cabeca-proporcional', [
      ['pos', ''],
      ['nome', rotuloNome],
      ['trilho', 'Chamados (atendidos e em aberto)'],
      ['pct', '% atendidos'],
    ]),
    lista,
  );
}

/** Distribuição em faixas: [{ faixa, total, pct }]. Sem interação. */
export function barrasFaixas(alvo, faixas) {
  const maiorPct = Math.max(1, ...faixas.map((f) => f.pct ?? 0));
  const lista = h('ul', { class: 'lista-faixas', role: 'list' });
  for (const f of faixas) {
    lista.append(
      h('li', { class: 'faixa' }, [
        h('span', { class: 'fx-nome', texto: f.faixa }),
        h('span', { class: 'fx-trilho', 'aria-hidden': 'true' }, h('span', { class: 'fx-barra', estilo: { width: `${(100 * (f.pct ?? 0)) / maiorPct}%` } })),
        h('span', { class: 'fx-valor' }, [h('strong', { texto: formatarPercentual(f.pct) }), ` ${formatarInteiro(f.total)}`]),
      ]),
    );
  }
  alvo.replaceChildren(lista);
}

/** Barra empilhada em SVG (atendidos e em aberto) para os blocos da abertura. */
export function barraServico(pctAtendidos, rotulo) {
  const pa = Math.max(0, Math.min(100, pctAtendidos ?? 0));
  return h(
    'div',
    { class: 'barra-servico', role: 'img', 'aria-label': rotulo },
    s('svg', { viewBox: '0 0 100 10', preserveAspectRatio: 'none', 'aria-hidden': 'true', focusable: 'false' }, [
      s('rect', { class: 'seg-atendido', x: 0, y: 0, width: pa, height: 10 }),
      s('rect', { class: 'seg-aberto', x: pa, y: 0, width: 100 - pa, height: 10 }),
    ]),
  );
}
