/**
 * Painel: baixa os dados, lê e grava o estado dos filtros na URL e redesenha
 * números e gráficos a cada mudança. Os cálculos ficam em dados.js; aqui só
 * se decide o que mostrar e como.
 */

import { decodificar, filtrar, percentual, resumir } from './dados.js';
import * as E from './estado.js';
import {
  formatarData,
  formatarDiaMes,
  formatarDias,
  formatarInteiro,
  formatarMes,
  formatarPercentual,
  formatarPercentualPequeno,
} from './formato.js';
import { barraServico, barrasFaixas, graficoMensal, h, linhasEmpilhadas, linhasProporcionais, tabela } from './graficos.js';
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
} from './recorte.js';

const MINIMO_CHAMADOS = 100;
const MINIMO_ATENDIDOS = 30;
const GRUPOS_VISIVEIS = 12;
const BAIRROS_VISIVEIS = 15;
// a partir desta largura os filtros ficam sempre abertos e o botão de abrir e fechar some (ver painel.css)
const TELA_LARGA = '(min-width: 960px)';

const $ = (id) => document.getElementById(id);

const app = {
  dados: null,
  catalogo: null,
  base: null,
  estado: null,
  verTodosGrupos: false,
  periodoAntesDoMes: null,
  meses: null,
  larguraMeses: 0,
  bairrosDaLista: null,
  temporizadorAnuncio: 0,
  teclado: false,
};

// ---------------------------------------------------------------------------
// Utilidades de texto

/** Dias com casa decimal só quando o valor não é inteiro (medianas podem dar 2,5). */
function diasTexto(valor) {
  return formatarDias(valor, typeof valor === 'number' && !Number.isInteger(valor) ? 1 : 0);
}

function pctDe(parte, total) {
  return formatarPercentual(percentual(parte, total));
}

/** Parcela da base inteira; acima de zero e abaixo de 0,1% vira "menos de 0,1%". */
function pctDaBase(parte) {
  return formatarPercentualPequeno(percentual(parte, app.base.total));
}

/** Trechos de leitura de recorte.js viram texto e <strong>. */
function trechos(lista) {
  return lista.map((t) => (typeof t === 'string' ? t : h('strong', { texto: t.forte })));
}

function textoIntervalo(inicio, fim) {
  return inicio === fim ? `em ${formatarMes(inicio)}` : `de ${formatarMes(inicio)} a ${formatarMes(fim)}`;
}

// ---------------------------------------------------------------------------
// Carga

async function baixar(caminho, tipo) {
  let resposta;
  try {
    resposta = await fetch(caminho);
  } catch (erro) {
    throw new Error(`falha de rede ao baixar ${caminho} (${erro.message})`);
  }
  if (!resposta.ok) throw new Error(`${caminho} respondeu HTTP ${resposta.status}`);
  return tipo === 'json' ? resposta.json() : resposta.arrayBuffer();
}

async function carregar() {
  const [buffer, dimensoes] = await Promise.all([
    baixar('./dados/chamados.bin', 'bin'),
    baixar('./dados/dimensoes.json', 'json'),
  ]);
  return decodificar(buffer, dimensoes);
}

function mostrarErro(erro) {
  console.error(erro);
  $('estado-carga').hidden = true;
  $('analise').hidden = true;
  $('estado-vazio').hidden = true;
  $('aviso-amostra').hidden = true;
  $('filtros').hidden = true;
  $('estado-erro').hidden = false;
  const nome = erro && erro.name ? erro.name : 'Erro';
  const mensagem = erro && erro.message ? erro.message : String(erro);
  $('erro-detalhe').textContent = `Detalhe técnico: ${nome}: ${mensagem}`;
}

function resumoDe(estado) {
  return resumir(app.dados, filtrar(app.dados, E.paraFiltro(estado)));
}

// ---------------------------------------------------------------------------
// Partes fixas (dependem só das dimensões)

function preencherFixos() {
  const dim = app.dados.dimensoes;
  for (const no of document.querySelectorAll('[data-periodo]')) {
    const valor = dim.periodo ? dim.periodo[no.dataset.periodo] : null;
    if (valor) no.textContent = formatarData(valor);
  }
  for (const no of document.querySelectorAll('[data-base="total"]')) no.textContent = formatarInteiro(app.dados.n);
  const tratamento = dim.tratamento ?? {};
  for (const no of document.querySelectorAll('[data-tratamento]')) {
    no.textContent = formatarInteiro(tratamento[no.dataset.tratamento]);
  }
  montarFunil(tratamento);

  const fim = formatarDiaMes(dim.periodo?.fim);
  if (dim.mes_parcial) {
    $('legenda-parcial').textContent = `${formatarMes(dim.mes_parcial)}: mês parcial (até ${fim})`;
    $('ano-parcial-texto').textContent = `${dim.mes_parcial.slice(0, 4)} vai só até ${fim} (parcial)`;
  } else {
    $('legenda-parcial').closest('li').hidden = true;
  }
  const fonte = dim.fonte ?? {};
  if (typeof fonte.url === 'string' && fonte.url.startsWith('https://')) $('link-fonte').href = fonte.url;
  if (fonte.baixado_em) $('baixado-em').textContent = `, arquivos baixados em ${formatarData(fonte.baixado_em)}`;
}

function montarFunil(t) {
  const topo = t.linhas_bronze;
  const etapas = [
    { texto: 'Linhas nos três arquivos anuais', valor: t.linhas_bronze },
    { texto: 'Versões antigas do mesmo chamado', valor: t.versoes_antigas_removidas, remove: true },
    { texto: 'Linhas depois da deduplicação', valor: t.linhas_silver },
    { texto: 'Chamados abertos antes de 2024', valor: t.fora_escopo_antigos, remove: true },
    { texto: 'Chamados na análise', valor: t.linhas_gold, final: true },
  ];
  $('funil').replaceChildren(
    ...etapas.map((e) => {
      const largura = topo > 0 && Number.isFinite(e.valor) ? Math.max(0.6, (100 * e.valor) / topo) : 0;
      const classe = ['etapa', e.remove ? 'remove' : '', e.final ? 'final' : ''].filter(Boolean).join(' ');
      return h('li', { class: classe }, [
        h('span', { class: 'etapa-texto' }, [
          h('span', { texto: e.texto }),
          h('strong', { texto: `${e.remove ? 'menos ' : ''}${formatarInteiro(e.valor)}` }),
        ]),
        h('span', { class: 'etapa-barra', 'aria-hidden': 'true', estilo: { width: `${largura}%` } }),
      ]);
    }),
  );
}

// ---------------------------------------------------------------------------
// Controles de filtro

function montarControles() {
  const { catalogo } = app;
  const dim = app.dados.dimensoes;

  const opcoesMes = () =>
    catalogo.meses.map((m, i) =>
      h('option', { value: i, texto: `${formatarMes(m)}${m === dim.mes_parcial ? ' (parcial)' : ''}` }),
    );
  $('filtro-de').replaceChildren(...opcoesMes());
  $('filtro-ate').replaceChildren(...opcoesMes());
  $('filtro-de').addEventListener('change', () => {
    const de = Number($('filtro-de').value);
    const { fim } = E.periodoEfetivo(app.estado, catalogo);
    app.periodoAntesDoMes = null;
    mudarEstado(E.definirPeriodo(app.estado, de, Math.max(de, fim), catalogo));
  });
  $('filtro-ate').addEventListener('change', () => {
    const ate = Number($('filtro-ate').value);
    const { inicio } = E.periodoEfetivo(app.estado, catalogo);
    app.periodoAntesDoMes = null;
    mudarEstado(E.definirPeriodo(app.estado, Math.min(inicio, ate), ate, catalogo));
  });

  const atalhos = [
    ...E.anosDisponiveis(catalogo).map((ano) => ({ ano, texto: String(ano) })),
    { ano: null, texto: 'Todo o período' },
  ];
  $('atalhos-ano').replaceChildren(
    ...atalhos.map((a) =>
      h('button', {
        type: 'button',
        class: 'chave',
        'data-ano': a.ano ?? 'todos',
        'aria-pressed': false,
        texto: a.texto,
        onclick: () => {
          app.periodoAntesDoMes = null;
          if (a.ano === null) mudarEstado(E.definirPeriodo(app.estado, null, null, catalogo));
          else mudarEstado(E.alternarAno(app.estado, a.ano, catalogo));
        },
      }),
    ),
  );

  $('filtro-rpa').replaceChildren(
    ...catalogo.rpas.map((rpa) =>
      h('button', {
        type: 'button',
        class: 'chave',
        'data-rpa': rpa,
        'aria-pressed': false,
        texto: `RPA ${rpa}`,
        onclick: () => mudarEstado(E.alternarRpa(app.estado, rpa, catalogo)),
      }),
    ),
  );

  $('filtro-bairro').addEventListener('change', (ev) => {
    const valor = ev.target.value;
    mudarEstado({ ...app.estado, bairro: valor === '' ? null : Number(valor) });
  });

  // tipos de serviço: caixas de marcar, dos grupos com mais chamados para os com menos
  const totalBase = new Map(app.base.porGrupo.map((g) => [g.indice, g.total]));
  const ordem = dim.grupos
    .map((_, i) => i)
    .sort((a, b) => (totalBase.get(b) ?? 0) - (totalBase.get(a) ?? 0) || a - b);
  $('lista-grupos').replaceChildren(
    ...ordem.map((g) => {
      const caixa = h('input', { type: 'checkbox', value: g, id: `opcao-grupo-${g}` });
      caixa.addEventListener('change', () => {
        const grupos = caixa.checked ? [...app.estado.grupos, g] : app.estado.grupos.filter((x) => x !== g);
        mudarEstado({ ...app.estado, grupos });
      });
      return h('label', { class: 'opcao-grupo', for: `opcao-grupo-${g}` }, [
        caixa,
        h('span', { class: 'og-nome', texto: dim.grupos[g].nome }),
        h('span', { class: 'og-total', texto: formatarInteiro(totalBase.get(g) ?? 0) }),
      ]);
    }),
  );

  const botaoGrupos = $('botao-grupos');
  const painelGrupos = $('painel-grupos');
  const abrirGrupos = (aberto) => {
    painelGrupos.hidden = !aberto;
    botaoGrupos.setAttribute('aria-expanded', String(aberto));
  };
  botaoGrupos.addEventListener('click', () => abrirGrupos(painelGrupos.hidden));
  $('grupos-fechar').addEventListener('click', () => {
    abrirGrupos(false);
    botaoGrupos.focus();
  });
  $('grupos-todos').addEventListener('click', () => mudarEstado({ ...app.estado, grupos: [] }));
  document.addEventListener('keydown', (ev) => {
    if (ev.key === 'Escape' && !painelGrupos.hidden) {
      abrirGrupos(false);
      botaoGrupos.focus();
    }
  });
  document.addEventListener('click', (ev) => {
    if (!painelGrupos.hidden && !$('controle-grupos').contains(ev.target)) abrirGrupos(false);
  });

  // abrir e fechar o bloco de filtros: só em tela estreita (no celular começa fechado);
  // em tela larga os controles ficam sempre abertos e o botão fica escondido pelo CSS
  const alternar = $('alternar-filtros');
  const telaLarga = window.matchMedia(TELA_LARGA);
  const definirAberto = (aberto) => {
    $('filtros-controles').hidden = !aberto;
    alternar.setAttribute('aria-expanded', String(aberto));
    alternar.textContent = aberto ? 'Fechar filtros' : 'Abrir filtros';
    if (!aberto) abrirGrupos(false);
  };
  definirAberto(telaLarga.matches);
  alternar.addEventListener('click', () => definirAberto(telaLarga.matches || $('filtros-controles').hidden));
  telaLarga.addEventListener('change', (ev) => {
    if (ev.matches) definirAberto(true);
  });

  const limpar = () => {
    app.periodoAntesDoMes = null;
    mudarEstado(E.estadoInicial());
  };
  $('limpar-filtros').addEventListener('click', limpar);
  $('vazio-limpar').addEventListener('click', () => {
    limpar();
    $('resumo-recorte').focus();
  });
  $('copiar-link').addEventListener('click', copiarLink);
  $('ver-todos-grupos').addEventListener('click', () => {
    app.verTodosGrupos = !app.verTodosGrupos;
    renderizar({ anunciar: false });
  });

  const grafico = $('grafico-mes');
  const redesenhar = () => {
    if (app.meses && !$('analise').hidden && Math.abs(grafico.clientWidth - app.larguraMeses) >= 4) desenharMeses();
  };
  if ('ResizeObserver' in window) new ResizeObserver(redesenhar).observe(grafico);
  else window.addEventListener('resize', redesenhar);
}

function montarOpcoesBairro() {
  const { estado, catalogo } = app;
  const chave = estado.rpas.join(',');
  if (app.bairrosDaLista === chave) return;
  app.bairrosDaLista = chave;
  const dim = app.dados.dimensoes;
  const rpas = estado.rpas.length > 0 ? estado.rpas : catalogo.rpas;
  const comIndice = dim.bairros.map((b, i) => ({ nome: b.nome, i }));
  const grupos = rpas.map((rpa) =>
    h(
      'optgroup',
      { label: `RPA ${rpa}` },
      comIndice
        .filter(({ i }) => catalogo.rpaDoBairro[i] === rpa)
        .map(({ nome, i }) => h('option', { value: i, texto: nome })),
    ),
  );
  const semRpa = estado.rpas.length > 0 ? [] : comIndice.filter(({ i }) => catalogo.rpaDoBairro[i] === null);
  if (semRpa.length > 0) {
    grupos.push(h('optgroup', { label: 'Sem RPA' }, semRpa.map(({ nome, i }) => h('option', { value: i, texto: nome }))));
  }
  // texto curto para não cortar no select; com RPA escolhida a lista já só tem os bairros dela
  $('filtro-bairro').replaceChildren(h('option', { value: '', texto: 'Todos os bairros' }), ...grupos);
}

function renderFiltros(r) {
  const { estado, catalogo } = app;
  const dim = app.dados.dimensoes;
  const { inicio, fim } = E.periodoEfetivo(estado, catalogo);
  $('filtro-de').value = String(inicio);
  $('filtro-ate').value = String(fim);

  const ano = E.anoSelecionado(estado, catalogo);
  const semPeriodo = estado.de === null && estado.ate === null;
  for (const botao of $('atalhos-ano').querySelectorAll('button')) {
    const valor = botao.dataset.ano;
    botao.setAttribute('aria-pressed', String(valor === 'todos' ? semPeriodo : Number(valor) === ano));
  }
  for (const botao of $('filtro-rpa').querySelectorAll('button')) {
    botao.setAttribute('aria-pressed', String(estado.rpas.includes(Number(botao.dataset.rpa))));
  }
  montarOpcoesBairro();
  $('filtro-bairro').value = estado.bairro === null ? '' : String(estado.bairro);
  for (const caixa of $('lista-grupos').querySelectorAll('input')) {
    caixa.checked = estado.grupos.includes(Number(caixa.value));
  }
  let textoGrupos = 'Todos os tipos';
  if (estado.grupos.length === 1) textoGrupos = dim.grupos[estado.grupos[0]].nome;
  else if (estado.grupos.length > 1) textoGrupos = `${estado.grupos.length} tipos escolhidos`;
  $('botao-grupos').textContent = textoGrupos;

  $('resumo-recorte').replaceChildren(
    'Mostrando ',
    h('strong', { texto: formatarInteiro(r.total) }),
    ` chamados (${pctDaBase(r.total)} da base)`,
  );

  $('etiquetas').replaceChildren(
    ...E.etiquetas(estado, catalogo).map((et) =>
      h(
        'li',
        {},
        h(
          'button',
          {
            type: 'button',
            class: 'etiqueta',
            'data-chave': `etiqueta-${et.campo}-${et.valor ?? ''}`,
            'aria-label': `Remover filtro: ${et.texto}`,
            onclick: () => {
              if (et.campo === 'periodo') app.periodoAntesDoMes = null;
              mudarEstado(E.removerEtiqueta(app.estado, et, catalogo));
            },
          },
          [h('span', { texto: et.texto }), h('span', { class: 'x', 'aria-hidden': 'true', texto: '×' })],
        ),
      ),
    ),
  );
}

async function copiarLink() {
  const botao = $('copiar-link');
  const url = window.location.href;
  let copiou = false;
  try {
    await navigator.clipboard.writeText(url);
    copiou = true;
  } catch {
    copiou = copiarPorSelecao(url);
  }
  const mensagem = copiou ? 'Link copiado' : 'Não deu para copiar: use a barra de endereço';
  botao.textContent = mensagem;
  $('anuncio').textContent = copiou ? 'Link deste recorte copiado.' : mensagem;
  window.setTimeout(() => {
    botao.textContent = 'Copiar link deste recorte';
  }, 2500);
}

function copiarPorSelecao(texto) {
  const campo = h('textarea', { class: 'visualmente-oculto', readonly: true });
  campo.value = texto;
  document.body.append(campo);
  campo.select();
  let ok = false;
  try {
    ok = document.execCommand('copy');
  } catch {
    ok = false;
  }
  campo.remove();
  return ok;
}

// ---------------------------------------------------------------------------
// Estado e redesenho

function mudarEstado(novo) {
  app.estado = E.normalizar(novo, app.catalogo);
  renderizar();
}

function atualizarUrl() {
  const busca = E.escreverEstado(app.estado, app.catalogo);
  const { pathname, hash, search } = window.location;
  const atual = `${pathname}${search}${hash}`;
  const nova = `${pathname}${busca ? `?${busca}` : ''}${hash}`;
  if (nova === atual) return;
  try {
    window.history.replaceState(null, '', nova);
  } catch {
    // aberto direto do disco: a URL não muda, o painel segue funcionando
  }
}

function restaurarFoco(chave, existia) {
  // com mouse ou toque o foco não volta para o gráfico (evita a dica presa na tela)
  if (!chave || !app.teclado) return;
  const alvo = document.querySelector(`[data-chave="${chave}"]`);
  if (alvo) alvo.focus({ preventScroll: true });
  else if (existia && document.activeElement === document.body) $('resumo-recorte').focus({ preventScroll: true });
}

function renderizar({ anunciar = true } = {}) {
  const ativo = document.activeElement;
  const comChave = ativo && ativo.closest ? ativo.closest('[data-chave]') : null;
  const chaveFoco = comChave ? comChave.dataset.chave : null;

  const { estado } = app;
  const filtrado = E.temFiltro(estado);
  const r = filtrado ? resumoDe(estado) : app.base;
  atualizarUrl();
  renderAbertura(r, filtrado);
  renderFiltros(r);
  renderAvisoAmostra(r);

  const vazio = r.total === 0;
  $('estado-vazio').hidden = !vazio;
  $('analise').hidden = vazio;
  if (!vazio) {
    // todos os gráficos usam o mesmo recorte, com todos os filtros (regras em recorte.js)
    renderMeses(r);
    renderGrupos(r);
    renderBairros(r);
    renderRpas(r);
    renderDias(r);
    renderAnos(r);
  }
  if (anunciar) anunciarTotal(r);
  restaurarFoco(chaveFoco, Boolean(chaveFoco));
}

function anunciarTotal(r) {
  window.clearTimeout(app.temporizadorAnuncio);
  app.temporizadorAnuncio = window.setTimeout(() => {
    $('anuncio').textContent =
      r.total === 0
        ? 'Nenhum chamado neste recorte.'
        : `Mostrando ${formatarInteiro(r.total)} chamados, ${pctDaBase(r.total)} da base.`;
  }, 350);
}

// ---------------------------------------------------------------------------
// Abertura

function renderServico(id, d, filtrado) {
  const corpo = $(id).querySelector('.servico-corpo');
  if (d.total === 0) {
    corpo.replaceChildren(h('p', { class: 'servico-vazio', texto: 'Sem chamados neste recorte.' }));
    return;
  }
  const atendidos = formatarPercentual(d.pctAtendidos);
  const emAberto = formatarPercentual(d.pctEmAberto);
  corpo.replaceChildren(
    h('p', { class: 'servico-total' }, [h('span', { class: 'numero-grande', texto: formatarInteiro(d.total) }), ' chamados']),
    h('p', { class: 'servico-parte', texto: `${formatarPercentual(d.pctDoTotal)} do total${filtrado ? ' do recorte' : ''}` }),
    barraServico(d.pctAtendidos, `${atendidos} atendidos e ${emAberto} em aberto`),
    h('p', { class: 'servico-legenda' }, [
      h('span', { class: 'leg-atendido' }, [h('strong', { texto: atendidos }), ' atendidos']),
      h('span', { class: 'leg-aberto' }, [h('strong', { texto: emAberto }), ' em aberto']),
    ]),
  );
}

function renderAbertura(r, filtrado) {
  $('manchete-pct').textContent = formatarPercentual(app.base.pctAtendidos);
  $('aviso-recorte').hidden = !filtrado;
  if (filtrado) {
    const filtros = E.etiquetas(app.estado, app.catalogo).map((e) => e.texto);
    $('aviso-recorte-detalhe').textContent =
      `Recorte: ${juntar(filtros)}. ${formatarInteiro(r.total)} chamados, ${pctDaBase(r.total)} da base.`;
  }
  renderServico('servico-iluminacao', r.destaques.iluminacao, filtrado);
  renderServico('servico-drenagem', r.destaques.drenagem, filtrado);
  $('geral-rotulo').textContent = filtrado ? 'No recorte' : 'Geral';
  $('geral-pct').textContent = formatarPercentual(r.pctAtendidos);
  $('sem-ilum-pct').textContent = formatarPercentual(r.destaques.semIluminacao.pctAtendidos);
}

function renderAvisoAmostra(r) {
  const aviso = $('aviso-amostra');
  if (r.total > 0 && r.total < MINIMO_CHAMADOS) {
    aviso.replaceChildren(
      h('strong', { texto: `Poucos chamados neste recorte (n = ${formatarInteiro(r.total)})` }),
      ': percentuais e medianas oscilam muito.',
    );
    aviso.hidden = false;
  } else {
    aviso.hidden = true;
  }
}

// ---------------------------------------------------------------------------
// Volume por mês

function desenharMeses() {
  const alvo = $('grafico-mes');
  app.larguraMeses = alvo.clientWidth;
  graficoMensal(alvo, { ...app.meses, aoClicar: clicarMes });
}

function clicarMes(mes) {
  const { catalogo } = app;
  const atual = E.mesSelecionado(app.estado, catalogo);
  if (atual === mes) {
    const anterior = app.periodoAntesDoMes;
    app.periodoAntesDoMes = null;
    mudarEstado(E.definirPeriodo(app.estado, anterior ? anterior.de : null, anterior ? anterior.ate : null, catalogo));
    return;
  }
  if (atual === null) app.periodoAntesDoMes = { de: app.estado.de, ate: app.estado.ate };
  mudarEstado(E.alternarMes(app.estado, mes, catalogo));
}

function leituraMeses(porMes) {
  const completos = porMes.filter((m) => !m.parcial && m.total > 0);
  if (completos.length < 2) return [];
  let maior = completos[0];
  let menor = completos[0];
  for (const m of completos) {
    if (m.total > maior.total) maior = m;
    if (m.total < menor.total) menor = m;
  }
  const media = completos.reduce((soma, m) => soma + m.total, 0) / completos.length;
  const semParcial = porMes.some((m) => m.parcial) ? ', sem contar o mês parcial' : '';
  const partes = [
    'Mês com mais chamados: ',
    h('strong', { texto: formatarMes(maior.mes) }),
    ` (${formatarInteiro(maior.total)}). Com menos: `,
    h('strong', { texto: formatarMes(menor.mes) }),
    ` (${formatarInteiro(menor.total)}). Média de ${formatarInteiro(Math.round(media))} por mês${semParcial}.`,
  ];
  if (completos.length >= 6) {
    partes.push(
      ' Os meses mais recentes tiveram menos tempo para mudar de situação, o que tende a deixar mais chamados em aberto neles.',
    );
  }
  return partes;
}

function renderMeses(r) {
  const dim = app.dados.dimensoes;
  const fim = formatarDiaMes(dim.periodo?.fim);
  const intervalo = textoIntervalo(r.periodo.inicio, r.periodo.fim);
  app.meses = {
    meses: r.porMes,
    selecionado: E.mesSelecionado(app.estado, app.catalogo),
    rotuloParcial: `parcial (até ${fim})`,
    rotuloGrafico:
      `Chamados por mês ${intervalo}, cada barra dividida em atendidos e em aberto. ` +
      'Use as setas para percorrer os meses e Enter para filtrar.',
  };
  desenharMeses();
  $('n-mes').textContent = `n = ${formatarInteiro(r.total)} chamados abertos ${intervalo}`;
  $('leitura-mes').replaceChildren(...leituraMeses(r.porMes));
  $('tabela-mes').replaceChildren(
    tabela({
      legenda: `Chamados por mês ${intervalo}`,
      colunas: [
        { titulo: 'Mês' },
        { titulo: 'Chamados', numero: true },
        { titulo: 'Atendidos', numero: true },
        { titulo: 'Em aberto', numero: true },
        { titulo: '% atendidos', numero: true },
      ],
      linhas: r.porMes.map((m) => [
        `${formatarMes(m.mes)}${m.parcial ? ` (parcial, até ${fim})` : ''}`,
        formatarInteiro(m.total),
        formatarInteiro(m.atendidos),
        formatarInteiro(m.emAberto),
        pctDe(m.atendidos, m.total),
      ]),
    }),
  );
}

// ---------------------------------------------------------------------------
// Grupos de serviço

function renderGrupos(r) {
  const { estado, catalogo } = app;
  const escolhidos = new Set(estado.grupos);
  const comFiltro = escolhidos.size > 0;
  // com grupo escolhido, só os escolhidos aparecem, com os números do recorte
  const todos = gruposDoGrafico(r, estado, app.dados.dimensoes);
  const visiveis = app.verTodosGrupos ? todos : todos.slice(0, GRUPOS_VISIVEIS);
  linhasEmpilhadas($('grafico-grupos'), {
    rotuloNome: 'Grupo de serviço',
    rotuloAcao: 'Ative para filtrar o painel por este grupo.',
    itens: visiveis.map((g) => ({
      chave: `grupo-${g.indice}`,
      nome: g.grupo,
      total: g.total,
      pctAtendidos: g.pctAtendidos,
      pctEmAberto: g.pctEmAberto,
      pressionado: escolhidos.has(g.indice),
      aoClicar: () => mudarEstado(E.alternarGrupo(app.estado, g.indice, catalogo)),
    })),
  });
  const botao = $('ver-todos-grupos');
  botao.hidden = todos.length <= GRUPOS_VISIVEIS;
  botao.textContent = app.verTodosGrupos ? `Mostrar só os ${GRUPOS_VISIVEIS} maiores` : `Ver todos os ${todos.length} grupos`;
  botao.setAttribute('aria-expanded', String(app.verTodosGrupos));
  $('n-grupos').textContent = textoNGrupos(todos, r.total, comFiltro);
  $('leitura-grupos').replaceChildren(...trechos(leituraGrupos(todos, r.total, comFiltro)));
  $('tabela-grupos').replaceChildren(
    tabela({
      legenda: comFiltro ? 'Chamados nos grupos escolhidos, no recorte' : 'Chamados por grupo de serviço',
      colunas: [
        { titulo: 'Grupo' },
        { titulo: 'Chamados', numero: true },
        { titulo: 'Atendidos', numero: true },
        { titulo: '% atendidos', numero: true },
        { titulo: '% em aberto', numero: true },
      ],
      linhas: todos.map((g) => [
        g.grupo,
        formatarInteiro(g.total),
        formatarInteiro(g.atendidos),
        formatarPercentual(g.pctAtendidos),
        formatarPercentual(g.pctEmAberto),
      ]),
    }),
  );
}

// ---------------------------------------------------------------------------
// Bairros e RPAs

function itemBairro(b, posicao, escolhido) {
  return {
    chave: `bairro-${b.indice}`,
    posicao,
    nome: b.bairro,
    detalhe: b.rpa === null ? null : `RPA ${b.rpa}`,
    total: b.total,
    pctAtendidos: b.pctAtendidos,
    pressionado: escolhido === b.indice,
    aoClicar: () => mudarEstado(E.alternarBairro(app.estado, b.indice, app.catalogo)),
  };
}

function renderBairros(r) {
  const { estado } = app;
  const escolhido = estado.bairro;
  const comFiltro = escolhido !== null;
  // com bairro escolhido, só ele aparece, com os números do recorte
  const lista = bairrosDoGrafico(r, estado, app.dados.dimensoes);
  const topo = lista.slice(0, BAIRROS_VISIVEIS);
  linhasProporcionais($('grafico-bairros'), {
    itens: topo.map((b, i) => itemBairro(b, i + 1, escolhido)),
    maximo: topo.length > 0 ? topo[0].total : 0,
    rotuloNome: 'Bairro',
    rotuloAcao: 'Ative para filtrar o painel por este bairro.',
  });
  let titulo = 'Bairros pelo número de chamados';
  if (comFiltro) titulo = 'Bairro escolhido';
  else if (lista.length > BAIRROS_VISIVEIS) titulo = `Os ${BAIRROS_VISIVEIS} bairros com mais chamados`;
  $('t-bairros-lista').textContent = titulo;
  $('n-bairros').textContent = textoNBairros(lista, r.total, comFiltro);
  $('leitura-bairros').replaceChildren(...trechos(leituraBairros(lista, r.total, comFiltro, BAIRROS_VISIVEIS)));
  $('tabela-bairros').replaceChildren(
    tabela({
      legenda: comFiltro ? 'Chamados no bairro escolhido, no recorte' : 'Chamados por bairro, do maior para o menor',
      colunas: [
        { titulo: 'Bairro' },
        { titulo: 'RPA', numero: true },
        { titulo: 'Chamados', numero: true },
        { titulo: 'Atendidos', numero: true },
        { titulo: '% atendidos', numero: true },
      ],
      linhas: lista.map((b) => [
        b.bairro,
        b.rpa === null ? '-' : String(b.rpa),
        formatarInteiro(b.total),
        formatarInteiro(b.atendidos),
        formatarPercentual(b.pctAtendidos),
      ]),
    }),
  );
}

function renderRpas(r) {
  const { estado, catalogo } = app;
  const comBairro = estado.bairro !== null;
  // com RPA escolhida, só as escolhidas; com bairro escolhido, só a RPA dele, com os números do bairro
  const lista = rpasDoGrafico(r, estado, catalogo.rpaDoBairro);
  linhasEmpilhadas($('grafico-rpa'), {
    rotuloNome: 'RPA',
    rotuloAcao: 'Ative para filtrar o painel por esta RPA.',
    itens: lista.map((x) => {
      const pressionado = x.rpa !== null && estado.rpas.includes(x.rpa);
      // a linha que aparece só por causa do bairro não vira filtro de RPA ao clicar
      const soDoBairro = comBairro && !pressionado;
      return {
        chave: `rpa-${x.rpa ?? 'sem'}`,
        nome: x.rpa === null ? 'Sem RPA' : `RPA ${x.rpa}`,
        detalhe: comBairro ? `só ${catalogo.dimensoes.bairros[estado.bairro].nome}` : null,
        total: x.total,
        pctAtendidos: x.pctAtendidos,
        pctEmAberto: x.pctEmAberto,
        pressionado,
        destacado: soDoBairro,
        aoClicar:
          x.rpa === null || soDoBairro ? null : () => mudarEstado(E.alternarRpa(app.estado, x.rpa, catalogo)),
      };
    }),
  });
  $('n-rpa').textContent = textoNRpas(lista, r.total, estado);
  $('leitura-rpa').replaceChildren(...trechos(leituraRpas(lista, r.total)));
}

// ---------------------------------------------------------------------------
// Dias até a última situação

function leituraDias(t) {
  if (t.n === 0) return 'Sem chamados atendidos com data válida para medir neste recorte.';
  const base = `Metade dos atendidos chegou à última situação em até ${diasTexto(t.mediana)}.`;
  const ultima = t.faixas.at(-1);
  if (t.media > 1.5 * t.mediana && t.pctDiasAcima90 !== null && ultima && ultima.total > 0) {
    return (
      `${base} A média fica bem acima da mediana porque poucos chamados com muitos dias pesam na soma: ` +
      `os de 91 dias ou mais são ${formatarPercentual(ultima.pct)} dos atendidos e somam ` +
      `${formatarPercentual(t.pctDiasAcima90)} de todos os dias.`
    );
  }
  return base;
}

function renderDias(r) {
  const t = r.tempo;
  const aviso = $('aviso-dias');
  if (t.n < MINIMO_ATENDIDOS) {
    aviso.replaceChildren(
      h('strong', {
        texto:
          t.n === 0
            ? 'Nenhum chamado atendido com data válida neste recorte'
            : `Menos de ${MINIMO_ATENDIDOS} chamados atendidos neste recorte (n = ${formatarInteiro(t.n)})`,
      }),
      t.n === 0 ? '.' : ': média e mediana de dias ficam instáveis.',
    );
    aviso.hidden = false;
  } else {
    aviso.hidden = true;
  }
  $('dias-mediana').textContent = diasTexto(t.mediana);
  $('dias-media').textContent = formatarDias(t.media, 1);
  const deAtendidos = t.n === r.atendidos ? '' : ` (de ${formatarInteiro(r.atendidos)} atendidos)`;
  $('n-dias').textContent = `n = ${formatarInteiro(t.n)} chamados atendidos com data válida${deAtendidos}`;
  $('leitura-dias').textContent = leituraDias(t);

  const ultima = t.faixas.at(-1);
  const medidas = [
    ['Percentil 75', diasTexto(t.p75)],
    ['Percentil 90', diasTexto(t.p90)],
    ['Máximo', diasTexto(t.maximo)],
    ['Chegaram em até 3 dias', formatarPercentual(t.pctAte3Dias)],
    [
      'Acima de 90 dias',
      `${formatarPercentual(ultima ? ultima.pct : null)} dos atendidos, ${formatarPercentual(t.pctDiasAcima90)} da soma de todos os dias`,
      true,
    ],
  ];
  $('outras-medidas').replaceChildren(
    ...medidas.map(([rotulo, valor, largo]) =>
      h('div', { class: largo ? 'largo' : null }, [h('dt', { texto: rotulo }), h('dd', { texto: valor })]),
    ),
  );
  barrasFaixas($('grafico-dias'), t.faixas);
}

// ---------------------------------------------------------------------------
// Comparação por ano de abertura

function renderAnos(r) {
  const { estado, catalogo } = app;
  const dim = app.dados.dimensoes;
  const anoEscolhido = E.anoSelecionado(estado, catalogo);
  const fim = formatarDiaMes(dim.periodo?.fim);
  const anoParcial = dim.mes_parcial ? Number(dim.mes_parcial.slice(0, 4)) : null;
  let algumInstavel = false;

  const linhas = r.porAno.map((a) => {
    const pressionado = anoEscolhido === a.ano;
    let parcial = null;
    if (a.parcial) parcial = a.ano === anoParcial && r.periodo.fim === dim.mes_parcial ? `parcial, até ${fim}` : 'parcial no período';
    const instavel = a.total > 0 && a.nDias < MINIMO_ATENDIDOS;
    if (instavel) algumInstavel = true;
    const marca = instavel ? h('span', { class: 'instavel', texto: ' *' }) : null;
    const botao = h(
      'button',
      {
        type: 'button',
        class: 'botao-ano',
        'aria-pressed': pressionado,
        'data-chave': `ano-${a.ano}`,
        'aria-label': `${a.ano}${parcial ? `, ${parcial}` : ''}. ${pressionado ? 'Filtro ativo; ative de novo para desfazer.' : 'Ative para filtrar o painel por este ano.'}`,
        onclick: () => {
          app.periodoAntesDoMes = null;
          mudarEstado(E.alternarAno(app.estado, a.ano, catalogo));
        },
      },
      [h('span', { class: 'ano', texto: String(a.ano) }), parcial ? h('span', { class: 'parcial', texto: parcial }) : null],
    );
    return h('tr', {}, [
      h('th', { scope: 'row' }, botao),
      h('td', { 'data-rotulo': 'Chamados', texto: formatarInteiro(a.total) }),
      h(
        'td',
        { 'data-rotulo': 'Atendidos' },
        h('span', { class: 'celula-pct' }, [
          h('span', { class: 'mini-barra', 'aria-hidden': 'true' }, [
            h('span', { class: 'seg seg-atendido', estilo: { width: `${a.pctAtendidos ?? 0}%` } }),
            h('span', { class: 'seg seg-aberto', estilo: { width: `${a.pctEmAberto ?? 0}%` } }),
          ]),
          h('strong', { texto: formatarPercentual(a.pctAtendidos) }),
        ]),
      ),
      h('td', { 'data-rotulo': 'Em aberto', texto: formatarPercentual(a.pctEmAberto) }),
      h('td', { 'data-rotulo': 'Mediana de dias' }, [diasTexto(a.diasMediana), marca]),
      h('td', { 'data-rotulo': 'Média de dias' }, [formatarDias(a.diasMedia, 1), marca ? marca.cloneNode(true) : null]),
    ]);
  });

  const cabecalho = ['Ano', 'Chamados', 'Atendidos', 'Em aberto', 'Mediana de dias', 'Média de dias'];
  $('tabela-anos').replaceChildren(
    h('table', { class: 'tabela-anos' }, [
      h('caption', { class: 'visualmente-oculto', texto: 'Chamados por ano de abertura: total, atendidos, em aberto e dias até a última situação dos atendidos' }),
      h('thead', {}, h('tr', {}, cabecalho.map((c) => h('th', { scope: 'col', texto: c })))),
      h('tbody', {}, linhas),
    ]),
  );
  const nDias = r.porAno.reduce((s, a) => s + a.nDias, 0);
  $('n-anos').textContent = `n = ${formatarInteiro(r.total)} chamados; dias calculados sobre ${formatarInteiro(nDias)} atendidos com data válida`;
  const aviso = $('aviso-anos');
  aviso.hidden = !algumInstavel;
  if (algumInstavel) {
    aviso.replaceChildren(
      h('strong', { texto: '* Menos de 30 atendidos no ano' }),
      ': média e mediana de dias ficam instáveis.',
    );
  }
}

// ---------------------------------------------------------------------------
// Início

async function iniciar() {
  document.addEventListener('keydown', () => {
    app.teclado = true;
  }, true);
  document.addEventListener('pointerdown', () => {
    app.teclado = false;
  }, true);
  try {
    app.dados = await carregar();
    app.catalogo = E.criarCatalogo(app.dados.dimensoes);
    app.base = resumir(app.dados);
    app.estado = E.lerEstado(window.location.search, app.catalogo);
    preencherFixos();
    $('estado-carga').hidden = true;
    $('filtros').hidden = false;
    $('analise').hidden = false;
    montarControles();
    renderizar({ anunciar: false });
  } catch (erro) {
    mostrarErro(erro);
  }
}

iniciar();
