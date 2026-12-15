# Single entry point for every test suite in the repo.
#
#   python -m venv .venv && source .venv/bin/activate
#   pip install -r requirements-dev.txt
#   make test            # everything except the dashboard
#   make test-dashboard  # needs: cd dashboard && npm ci (once)
#
# Each Lambda is a self-contained package (its own pyproject + tests), so
# suites run per-directory — module names like `handler` repeat across
# Lambdas and would collide in a single pytest run.

PY ?= python

# Lambdas whose tests run from their own directory.
CLOUD_LAMBDAS := admin admin_cameras alert_handler booth_wine_agent cameras \
                 dashboard_push rest_api street_narrator \
                 vlm_cost_aggregator zones_calibrator

# Edge components: component name / artifact version pairs.
EDGE_SUITES := com.demo.nvr.kvs.producer/artifacts/1.0.0 \
               com.demo.nvr.street.analyze/artifacts/1.0.0 \
               com.demo.wine.select/artifacts/1.0.0

.PHONY: test test-cloud test-edge test-infra test-dashboard

test: test-cloud test-edge test-infra

test-cloud:
	@set -e; for d in $(CLOUD_LAMBDAS); do \
		echo "== cloud/lambdas/$$d"; \
		( cd cloud/lambdas/$$d && $(PY) -m pytest tests -q ); \
	done
	@echo "== cloud/lambdas/vlm_gateway (needs vlm_shared layer on PYTHONPATH)"
	@( cd cloud/lambdas/vlm_gateway && \
	   PYTHONPATH=../../layers/vlm_shared/python $(PY) -m pytest tests -q )
	@echo "== cloud/layers/vlm_shared"
	@( cd cloud/layers/vlm_shared && $(PY) -m pytest -q )

test-edge:
	@set -e; for d in $(EDGE_SUITES); do \
		echo "== greengrass/components/$$d"; \
		( cd greengrass/components/$$d && $(PY) -m pytest tests -q ); \
	done

test-infra:
	@echo "== infra"
	@( cd infra && $(PY) -m pytest tests -q )

test-dashboard:
	@echo "== dashboard"
	@( cd dashboard && npx vitest run )
