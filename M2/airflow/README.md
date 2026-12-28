# Airflow: marketsim_certification

copied Lab 9 (files/airflow) as mentioned in the M2 Description, Changed: the project and image names, and three read-only volumes for the raw pack (M1/pipeline/data/), SQL files (M2/sql/) and schema.sql.

The DAG rebuilds the warehouse from the raw files: check_inputs, clean_bars, load_dimensions, load_facts, quality_gate, build_daily, the metric tasks in parallel, scorecard, report.

## Run
docker network create data_engineering
cd M2/warehouse
docker compose up -d db adminer
cd ../airflow
docker compose build
docker compose up airflow-init
docker compose up -d

Open http://localhost:8080 (airflow / airflow), unpause marketsim_certification and trigger it.

## Schedule
Every Monday at 06:00 UTC, catchup=False: the pack only changes when a new export is added, and every run rebuilds everything, so missed weeks need no re-run. We trigger it by hand after any change.

## Dashboard Setup(Superset)
cd M2/superset
docker compose up -d --build
Open http://localhost:8088
Username: admin
Password: admin
Go to Settings → Database Connections → + Database.
Select PostgreSQL and enter:
Host: db
Port: 5432
Database: marketsim
Username: root
Password: root
Click Test Connection and save.
Navigate to Dashboards → Import Dashboards.
Upload the exported MarketSim certification dashboard ZIP file.
Open MarketSim certification and refresh.

Note: The data_engineering network and warehouse must be running.