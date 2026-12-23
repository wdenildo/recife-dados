.PHONY: setup bronze silver gold checks test lint format all dashboard prints achados painel-dados painel-web clean

UV ?= uv
RUN = $(UV) run
PORTA ?= 8599
PORTA_WEB ?= 8600
PAINEL_LOCAL ?= /tmp/painel-local

setup:
	$(UV) sync

bronze:
	$(RUN) python -m recife156 bronze

silver:
	$(RUN) python -m recife156 silver

gold:
	$(RUN) python -m recife156 gold

checks:
	$(RUN) python -m recife156 checks

test:
	$(RUN) pytest -q

lint:
	$(RUN) ruff check .
	$(RUN) ruff format --check .

format:
	$(RUN) ruff check --fix .
	$(RUN) ruff format .

all: setup bronze silver gold checks lint test

dashboard:
	$(RUN) streamlit run app/dashboard.py --server.port $(PORTA) --server.headless true

achados:
	$(RUN) python scripts/achados.py

# dados do painel web estático (site/dados), lidos só da gold
painel-dados:
	$(RUN) python scripts/exportar_painel.py

# painel web servido no subcaminho /recife-dados/, como fica publicado
painel-web: painel-dados
	rm -rf $(PAINEL_LOCAL)
	mkdir -p $(PAINEL_LOCAL)/recife-dados
	cp -R site/. $(PAINEL_LOCAL)/recife-dados/
	@echo "Painel em http://localhost:$(PORTA_WEB)/recife-dados/"
	$(RUN) python -m http.server $(PORTA_WEB) --bind 127.0.0.1 --directory $(PAINEL_LOCAL)

# precisa do chromium do playwright: uv run playwright install chromium
prints:
	$(RUN) python scripts/capturar_prints.py --porta $(PORTA)

clean:
	rm -rf data/bronze data/silver data/gold
	rm -rf .pytest_cache .ruff_cache
	find . -type d -name __pycache__ -not -path "./.venv/*" -prune -exec rm -rf {} +
