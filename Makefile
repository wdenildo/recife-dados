.PHONY: setup bronze silver gold checks test lint format all dashboard prints achados clean

UV ?= uv
RUN = $(UV) run
PORTA ?= 8599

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

# precisa do chromium do playwright: uv run playwright install chromium
prints:
	$(RUN) python scripts/capturar_prints.py --porta $(PORTA)

clean:
	rm -rf data/bronze data/silver data/gold
	rm -rf .pytest_cache .ruff_cache
	find . -type d -name __pycache__ -not -path "./.venv/*" -prune -exec rm -rf {} +
