REPORTING_MONTH ?= 2024-06-30
DBT_DIR = dbt

.PHONY: seed run test clean

seed:
	python src/generate_data.py

run:
	python validation/check_source_data.py
	cd $(DBT_DIR) && dbt seed --profiles-dir .
	cd $(DBT_DIR) && dbt run --profiles-dir . --vars '{"reporting_month": "$(REPORTING_MONTH)"}'
	cd $(DBT_DIR) && dbt test --profiles-dir . --vars '{"reporting_month": "$(REPORTING_MONTH)"}'
	python src/report_writer.py

test:
	pytest tests/ -v

clean:
	rm -rf dbt/target dbt/dbt_packages dbt/logs
	find . -name "__pycache__" -type d -exec rm -rf {} + 2>/dev/null || true
