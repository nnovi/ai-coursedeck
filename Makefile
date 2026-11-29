.PHONY: install run run-local score test ingest index eval-retrieval ask eval-answers rag

install:
	python -m venv .venv
	.venv/bin/pip install -e ".[dev]" || .venv/Scripts/pip install -e ".[dev]"

run:          ## run missing API experiments and score everything
	python main.py

run-local:    ## also run local Ollama experiments
	python main.py --local

score:        ## recompute metrics from saved results only
	python main.py --score-only

ingest:       ## RAG corpus: fetch missing files, parse, clean, dedup, chunk
	python -m coursedeck.rag.corpus fetch
	python -m coursedeck.rag.ingest

index:        ## embed chunks (cached) and build the Qdrant collections
	python -m coursedeck.rag.index build

eval-retrieval: ## recall@k / MRR of all retrieval configurations
	python -m coursedeck.rag.eval_retrieval

eval-answers: ## answer testset with every prompt, LLM judge, thresholds
	python -m coursedeck.rag.eval_answers --judge --check

rag:          ## the whole RAG part: index, retrieval eval, answer eval (= python main.py --rag)
	python main.py --rag

ask:          ## answer one question with citations: make ask Q="..."
	python -m coursedeck.rag.answer "$(Q)"

test:
	python -m pytest -q
