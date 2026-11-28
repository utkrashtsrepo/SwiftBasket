# SwiftBasket — common commands. Run `make -f tasks.mk help`.
# Set SWIFTBASKET_DB_URL if your database is not the docker-compose default.
PY ?= python

help:
	@echo "make install     install Python and front-end packages"
	@echo "make data        generate synthetic data and load PostgreSQL (first time, ~2 min)"
	@echo "make api         run the API on http://localhost:8000"
	@echo "make web         run the front end on http://localhost:5173"
	@echo "make test        run backend and front-end tests"
	@echo "make discovery   run Phase 2 discovery SQL"
	@echo "make experiment  run power analysis, 14-day simulation and experiment SQL"
	@echo "make dashboard   build dashboard/swiftbasket_dashboard.html"
	@echo "make all         data + discovery + experiment + dashboard"

install:
	$(PY) -m pip install -r requirements.txt
	cd app/frontend && npm install

data:
	$(PY) -m analytics.bootstrap

api:
	uvicorn app.backend.main:app --reload --port 8000

web:
	cd app/frontend && npm run dev

test:
	$(PY) -m pytest -q
	cd app/frontend && npm test

discovery:
	$(PY) -m analytics.run_sql sql/discovery --quiet

experiment:
	$(PY) -m experimentation.power_analysis
	$(PY) -m experimentation.simulate_experiment
	$(PY) -m experimentation.analyze_experiment

dashboard:
	$(PY) -m dashboard.build_dashboard

all: data discovery experiment dashboard

.PHONY: help install data api web test discovery experiment dashboard all
