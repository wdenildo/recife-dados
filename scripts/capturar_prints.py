"""Sobe o painel em modo headless, tira os prints de docs/ e derruba o servidor.

Uso: uv run python scripts/capturar_prints.py [--porta 8599]
Precisa do chromium do playwright: uv run playwright install chromium
"""

from __future__ import annotations

import argparse
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

from PIL import Image
from playwright.sync_api import sync_playwright

RAIZ = Path(__file__).resolve().parents[1]
DOCS = RAIZ / "docs"

PRINTS = [
    ("Visão geral", "painel-visao-geral.png"),
    ("Bairros e RPAs", "painel-bairros.png"),
    ("Dias até a última situação", "painel-dias-ultima-situacao.png"),
]

CSS_LIMPO = """
header[data-testid="stHeader"], [data-testid="stToolbar"],
[data-testid="stStatusWidget"], [data-testid="stDecoration"] {display: none !important;}
"""


def esperar_servidor(url: str, limite_s: int = 60) -> None:
    fim = time.time() + limite_s
    while time.time() < fim:
        try:
            with urllib.request.urlopen(f"{url}/_stcore/health", timeout=2) as resp:
                if resp.read().strip() == b"ok":
                    return
        except OSError:
            time.sleep(1)
    raise RuntimeError(f"o painel não respondeu em {limite_s}s")


def conferir_imagem(caminho: Path) -> None:
    """Falha se a imagem for quase toda de uma cor só (tela branca ou vazia)."""
    with Image.open(caminho) as img:
        rgb = img.convert("RGB").resize((200, 200))
        contagem = rgb.getcolors(maxcolors=200 * 200) or []
    total = sum(n for n, _ in contagem)
    nao_brancos = sum(n for n, (r, g, b) in contagem if r + g + b < 720) / total
    cores = len(contagem)
    if nao_brancos < 0.05 or cores < 50:
        raise RuntimeError(
            f"{caminho.name} parece vazia ({nao_brancos:.1%} não branco, {cores} cores)"
        )
    print(f"  {caminho.name}: {nao_brancos:.1%} de pixels com conteúdo, {cores} cores")


def capturar(url: str) -> None:
    DOCS.mkdir(exist_ok=True)
    with sync_playwright() as p:
        navegador = p.chromium.launch()
        pagina = navegador.new_page(viewport={"width": 1400, "height": 2000})
        pagina.goto(url, wait_until="networkidle")
        pagina.add_style_tag(content=CSS_LIMPO)
        pagina.get_by_role("tab", name="Visão geral").wait_for(timeout=60_000)
        for aba, arquivo in PRINTS:
            pagina.get_by_role("tab", name=aba).click()
            painel = pagina.locator('[role="tabpanel"]:visible')
            painel.locator(".js-plotly-plot").first.wait_for(timeout=60_000)
            pagina.wait_for_timeout(2500)  # animação dos gráficos
            erros = pagina.locator('[data-testid="stException"]').count()
            if erros:
                raise RuntimeError(f"aba '{aba}' mostrou {erros} erro(s) do Streamlit")
            destino = DOCS / arquivo
            rodape = pagina.locator(".rodape").bounding_box()
            altura = int(rodape["y"] + rodape["height"] + 40) if rodape else 1750
            pagina.screenshot(
                path=str(destino), clip={"x": 0, "y": 0, "width": 1400, "height": altura}
            )
            conferir_imagem(destino)
        navegador.close()


def main() -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("--porta", type=int, default=8599)
    args = parser.parse_args()
    url = f"http://localhost:{args.porta}"

    comando = [sys.executable, "-m", "streamlit", "run", str(RAIZ / "app" / "dashboard.py")]
    comando += ["--server.port", str(args.porta), "--server.headless", "true"]
    processo = subprocess.Popen(
        comando, cwd=RAIZ, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
    )
    try:
        esperar_servidor(url)
        capturar(url)
    finally:
        processo.terminate()
        try:
            processo.wait(timeout=15)
        except subprocess.TimeoutExpired:
            processo.kill()
    print(f"prints salvos em {DOCS.relative_to(RAIZ)}/")
    return 0


if __name__ == "__main__":
    sys.exit(main())
