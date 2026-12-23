"""Painel web estático (site/): index.html, caminhos relativos, recursos só locais,
textos proibidos e autoria.

Roda sem rede e sem navegador: lê os arquivos e analisa o HTML com html.parser.
"""

from __future__ import annotations

import codecs
import re
from html.parser import HTMLParser
from pathlib import Path

import pytest

from recife156.config import RAIZ_PROJETO

SITE = RAIZ_PROJETO / "site"
INDEX = SITE / "index.html"
CSS = SITE / "css" / "painel.css"
PAINEL_JS = SITE / "js" / "painel.js"

REPOSITORIO = "https://github.com/wdenildo/recife-dados"
LINKEDIN = "https://www.linkedin.com/in/wdenildojunior"
ODBL = "https://opendatacommons.org/licenses/odbl/1-0/"
NAMESPACE_SVG = "http://www.w3.org/"

EXTENSOES_TEXTO = {".html", ".css", ".js", ".mjs", ".json", ".svg", ".md", ".txt"}
TRAVESSOES = ("\u2013", "\u2014")
ROTULOS_PROIBIDOS = ("tempo de atendimento", "resolução", "resolucao", "tempo de resposta")

# Os termos sobre ferramentas ficam em rot13 para que este arquivo não contenha o que procura.
_TERMOS_ROT13 = (
    "pynhqr",
    "naguebcvp",
    "pung tcg",
    "pungtcg",
    "bcranv",
    "pbcvybg",
    "trzvav",
    "vagryvtêapvn negvsvpvny",
    "vagryvtrapvn negvsvpvny",
    "zbqryb qr yvathntrz",
    "trenqb cbe",
    "trenqb nhgbzngvpnzragr",
    "nffvfgragr",
)
_PALAVRAS_ROT13 = ("tcg", "tebx", "yyz")
_SIGLA_ROT13 = "VN"


def _rot13(texto: str) -> str:
    return codecs.decode(texto, "rot13")


TERMOS = tuple(_rot13(t) for t in _TERMOS_ROT13)
PALAVRAS = tuple(_rot13(p) for p in _PALAVRAS_ROT13)
SIGLA = _rot13(_SIGLA_ROT13)


# ---------------------------------------------------------------------------
# Leitura e análise


class _Coletor(HTMLParser):
    def __init__(self) -> None:
        super().__init__(convert_charrefs=True)
        self.tags: list[tuple[str, dict[str, str]]] = []
        self.titulo = ""
        self._no_titulo = False

    def handle_starttag(self, tag: str, attrs: list[tuple[str, str | None]]) -> None:
        self.tags.append((tag, {nome: valor or "" for nome, valor in attrs}))
        self._no_titulo = tag == "title"

    def handle_endtag(self, tag: str) -> None:
        if tag == "title":
            self._no_titulo = False

    def handle_data(self, data: str) -> None:
        if self._no_titulo:
            self.titulo += data


def ler_texto(caminho: Path) -> str:
    if not caminho.is_file():
        raise FileNotFoundError(f"arquivo não encontrado: {caminho}")
    return caminho.read_text(encoding="utf-8")


def analisar(html: str) -> _Coletor:
    coletor = _Coletor()
    coletor.feed(html)
    coletor.close()
    return coletor


def lang_do_documento(html: str) -> str | None:
    for tag, attrs in analisar(html).tags:
        if tag == "html":
            return attrs.get("lang") or None
    return None


def referencias(html: str) -> list[tuple[str, str]]:
    """(tag, valor) de todo src e href do documento."""
    saida: list[tuple[str, str]] = []
    for tag, attrs in analisar(html).tags:
        for nome in ("src", "href"):
            if nome in attrs:
                saida.append((tag, attrs[nome].strip()))
    return saida


def _externo(valor: str) -> bool:
    if valor.lower().startswith("data:"):
        return False
    return bool(re.match(r"^(?:[a-z][a-z0-9+.-]*:|//)", valor, re.IGNORECASE))


def caminhos_absolutos(html: str) -> list[str]:
    """src/href que começam com "/" (quebram no subcaminho /recife-dados/)."""
    return [valor for _, valor in referencias(html) if valor.startswith("/")]


def recursos_externos(html: str) -> list[str]:
    """src/href que carregariam script, estilo, fonte ou imagem de outro domínio."""
    return [valor for tag, valor in referencias(html) if tag != "a" and _externo(valor)]


def urls_http(texto: str) -> list[str]:
    encontradas = re.findall(r"https?://[^\s'\"`)<>]+", texto)
    return [u for u in encontradas if not u.startswith(NAMESPACE_SVG)]


def urls_css(texto: str) -> list[str]:
    return [m.strip().strip("'\"") for m in re.findall(r"url\(([^)]*)\)", texto)]


def importacoes_js(texto: str) -> list[str]:
    estaticas = re.findall(
        r"""^\s*(?:import|export)\b[^'"]*?\bfrom\s*['"]([^'"]+)['"]""", texto, re.MULTILINE
    )
    dinamicas = re.findall(r"""import\(\s*['"]([^'"]+)['"]""", texto)
    return estaticas + dinamicas


def termos_proibidos(texto: str) -> list[str]:
    baixo = texto.lower()
    achados = [t for t in ROTULOS_PROIBIDOS if t in baixo]
    achados += [f"travessão U+{ord(t):04X}" for t in TRAVESSOES if t in texto]
    achados += [t for t in TERMOS if t in baixo]
    achados += [p for p in PALAVRAS if re.search(rf"\b{re.escape(p)}\b", baixo)]
    if re.search(rf"\b{SIGLA}\b", texto):
        achados.append(SIGLA)
    return achados


def _arquivos_texto() -> list[Path]:
    return sorted(
        p
        for p in SITE.rglob("*")
        if p.is_file() and (p.suffix in EXTENSOES_TEXTO or p.name.startswith("."))
    )


@pytest.fixture(scope="module")
def html() -> str:
    return ler_texto(INDEX)


# ---------------------------------------------------------------------------
# Funções de apoio: entrada vazia, dado inválido e arquivo inexistente


def test_ler_texto_arquivo_inexistente(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError, match="não encontrado"):
        ler_texto(tmp_path / "nao-existe.html")


def test_analise_de_entrada_vazia() -> None:
    assert lang_do_documento("") is None
    assert referencias("") == []
    assert caminhos_absolutos("") == []
    assert recursos_externos("") == []
    assert termos_proibidos("") == []
    assert urls_http("") == []
    assert importacoes_js("") == []


def test_analise_de_html_malformado() -> None:
    quebrado = (
        "<html lang=pt-BR><p><link rel=stylesheet href='https://cdn.exemplo.com/a.css'>"
        "<img src=//img.exemplo.com/a.png><a href='https://exemplo.com'>x"
        "<img src='data:image/png;base64,AAAA'><script src='/x.js'>"
    )
    assert lang_do_documento(quebrado) == "pt-BR"
    assert caminhos_absolutos(quebrado) == ["//img.exemplo.com/a.png", "/x.js"]
    assert recursos_externos(quebrado) == [
        "https://cdn.exemplo.com/a.css",
        "//img.exemplo.com/a.png",
    ]
    assert lang_do_documento("<html><body>sem idioma") is None


def test_detector_de_termos() -> None:
    assert termos_proibidos("O Tempo de Atendimento caiu") == ["tempo de atendimento"]
    assert termos_proibidos("um\u2014dois") == ["travessão U+2014"]
    assert termos_proibidos(f"feito com {SIGLA}") == [SIGLA]
    assert termos_proibidos(f"texto {TERMOS[0].upper()}") == [TERMOS[0]]
    # palavras comuns que contêm as letras da sigla não contam
    assert termos_proibidos("Média de dias, iluminação e vias da RPA 6") == []


def test_detector_de_urls_e_importacoes() -> None:
    codigo = (
        "import { a } from './a.js';\n"
        "import {\n  b,\n} from 'https://cdn.exemplo.com/b.js';\n"
        "const svg = 'http://www.w3.org/2000/svg';\n"
        "const m = await import('./c.js');\n"
    )
    assert importacoes_js(codigo) == ["./a.js", "https://cdn.exemplo.com/b.js", "./c.js"]
    assert urls_http(codigo) == ["https://cdn.exemplo.com/b.js"]
    assert urls_css("a { background: url('../x.png') } b { src: url(\"/y.woff2\") }") == [
        "../x.png",
        "/y.woff2",
    ]


# ---------------------------------------------------------------------------
# index.html


def test_index_existe_com_lang_pt_br(html: str) -> None:
    assert INDEX.is_file()
    assert lang_do_documento(html) == "pt-BR"
    assert html.lstrip().lower().startswith("<!doctype html>")


def test_metadados(html: str) -> None:
    coletor = analisar(html)
    assert coletor.titulo.strip()
    metas = [attrs for tag, attrs in coletor.tags if tag == "meta"]
    por_nome = {m.get("name") or m.get("property"): m.get("content", "") for m in metas}
    for chave in ("description", "viewport", "og:title", "og:description", "og:type"):
        assert por_nome.get(chave), f"meta {chave} ausente ou vazia"
    assert any("charset" in m for m in metas)


def test_sem_caminho_absoluto(html: str) -> None:
    assert caminhos_absolutos(html) == []


def test_sem_script_estilo_ou_fonte_externos(html: str) -> None:
    assert recursos_externos(html) == []
    for tag, attrs in analisar(html).tags:
        if tag == "script":
            assert attrs.get("src", "").startswith("./"), attrs
        if tag == "link":
            assert attrs.get("href", "").startswith("./"), attrs
        if tag == "style":
            pytest.fail("estilo embutido no HTML")


def test_recursos_locais_existem(html: str) -> None:
    faltando = []
    for _, valor in referencias(html):
        if not valor or valor.startswith("#") or _externo(valor):
            continue
        caminho = (SITE / valor.split("?")[0].split("#")[0]).resolve()
        if not caminho.exists():
            faltando.append(valor)
    assert faltando == []


def test_ids_usados_pelo_painel_existem(html: str) -> None:
    ids = {attrs["id"] for _, attrs in analisar(html).tags if "id" in attrs}
    usados = set(re.findall(r"\$\('([\w-]+)'\)", ler_texto(PAINEL_JS)))
    assert len(usados) >= 20
    assert sorted(usados - ids) == []


def test_autoria_e_links(html: str) -> None:
    assert "Wdenildo Júnior" in html
    assert "Analista de Dados" in html
    links = [attrs for tag, attrs in analisar(html).tags if tag == "a"]
    hrefs = {a.get("href", "") for a in links}
    for esperado in (REPOSITORIO, LINKEDIN, ODBL):
        assert esperado in hrefs, esperado
    assert any(h.startswith("https://dados.recife.pe.gov.br/") for h in hrefs)
    for a in links:
        if _externo(a.get("href", "")):
            assert "noopener" in a.get("rel", "").split(), a


def test_regioes_acessiveis(html: str) -> None:
    tags = analisar(html).tags
    assert any(attrs.get("aria-live") == "polite" for _, attrs in tags)
    selects = [attrs["id"] for tag, attrs in tags if tag == "select"]
    rotulados = {attrs.get("for") for tag, attrs in tags if tag == "label"}
    assert selects
    assert set(selects) <= rotulados
    assert "Carregando os dados..." in html
    assert "Não foi possível carregar os dados. Recarregue a página." in html


# ---------------------------------------------------------------------------
# CSS, JS e arquivos de apoio


def test_css_e_js_sem_dominio_externo() -> None:
    arquivos = sorted(SITE.rglob("*.js")) + sorted(SITE.rglob("*.css"))
    assert len(arquivos) >= 5
    for arquivo in arquivos:
        texto = ler_texto(arquivo)
        assert urls_http(texto) == [], arquivo.name
        assert "@import" not in texto, arquivo.name
        for url in urls_css(texto):
            assert not url.startswith("/") and not _externo(url), (arquivo.name, url)
        for modulo in importacoes_js(texto):
            assert modulo.startswith("./"), (arquivo.name, modulo)
        assert "document.cookie" not in texto, arquivo.name


def test_caminhos_de_dados_relativos() -> None:
    texto = ler_texto(PAINEL_JS)
    caminhos = re.findall(r"""['"`]([./]*dados/[\w.-]+)['"`]""", texto)
    assert set(caminhos) == {"./dados/chamados.bin", "./dados/dimensoes.json"}


def test_fontes_locais_com_swap() -> None:
    css = ler_texto(CSS)
    blocos = re.findall(r"@font-face\s*\{([^}]*)\}", css)
    familias: dict[str, str] = {}
    for bloco in blocos:
        familia = re.search(r"font-family:\s*['\"]?([\w ]+)", bloco)
        assert familia
        assert re.search(r"font-display:\s*swap", bloco)
        for url in urls_css(bloco):
            assert (CSS.parent / url).resolve().is_file(), url
        familias[familia.group(1).strip()] = bloco
    assert {"Sora", "Manrope"} <= set(familias)


def test_favicon_e_nojekyll() -> None:
    favicon = ler_texto(SITE / "favicon.svg")
    assert "<svg" in favicon
    assert "<text" not in favicon
    assert "#3FB68B" in favicon.upper() and "#F4A640" in favicon.upper()
    nojekyll = SITE / ".nojekyll"
    assert nojekyll.is_file()
    assert nojekyll.stat().st_size == 0


def test_site_sem_textos_proibidos() -> None:
    arquivos = _arquivos_texto()
    assert INDEX in arquivos
    problemas = {
        str(p.relative_to(SITE)): achados
        for p in arquivos
        if (achados := termos_proibidos(ler_texto(p)))
    }
    assert problemas == {}


def test_nomes_de_arquivo_sem_termos_proibidos() -> None:
    nomes = [str(p.relative_to(SITE)) for p in SITE.rglob("*")]
    assert nomes
    assert [n for n in nomes if termos_proibidos(n.replace("-", " ").replace("_", " "))] == []
