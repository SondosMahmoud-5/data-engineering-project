# Milestone 2

Airflow rebuilds a PostgreSQL warehouse from the raw pack and computes the certification metrics in SQL
Superset shows the results. 
The SQL files are in `M2/sql/` (not `airflow/dags/sql/`), and Airflow mounts them read-only.

## Architecture

```
┌──────────────────────────────────────────────┐
│ Raw pack: M1/pipeline/data                   │
│ bars, symbols, calendar, runs, vendor,       │
│ events, regime labels (mounted read-only)    │
└──────────────────────────────────────────────┘
                        │
                        │  reads
                        ▼
┌──────────────────────────────────────────────┐
│ Airflow (M2/airflow)                         │
│ DAG marketsim_certification:                 │
│ check inputs -> clean (Milestone 1 module)   │
│ -> load dimensions and facts -> quality gate │
│ -> daily bars -> metrics in SQL (parallel)   │
│ -> scorecard -> report                       │
└──────────────────────────────────────────────┘
                        │
                        │  writes
                        ▼
┌──────────────────────────────────────────────┐
│ Warehouse (M2/warehouse)                     │
│ PostgreSQL "db" (+ Adminer on port 5050):    │
│ dimensions, facts, metric tables, scorecard  │
└──────────────────────────────────────────────┘
                        │
                        │  reads
                        ▼
┌──────────────────────────────────────────────┐
│ Superset (M2/superset)                       │
│ dashboard MarketSim certification:           │
│ Scorecard, Market behavior, Data quality     │
└──────────────────────────────────────────────┘

All three stacks share the Docker network data_engineering (the warehouse is "db").
```

## Run from a clean clone

Needs Docker Desktop with at least 6 GB of memory. From the repository root:

```
git clone https://github.com/SondosMahmoud-5/data-engineering-project.git
cd data-engineering-project
docker network create data_engineering

cd M2/warehouse
docker compose up -d db adminer

cd ../airflow
docker compose build
docker compose up airflow-init
docker compose up -d
```

Open http://localhost:8080 (airflow / airflow), unpause `marketsim_certification`, trigger it and wait until every task is green (about an hour).

```
docker compose down
cd ../superset
docker compose up -d --build
```

Open http://localhost:8088 (admin / admin), go to Dashboards then Import, choose `M2/superset/dashboard_export_*.zip` and enter the database password `root`. Open MarketSim certification.

## Documents

- `data_dictionary.md`: tables, metric policies, regime rule, thresholds
- `Certification_Report.md`: which runs are certified, and why
- `airflow/README.md`: the Airflow setup and the schedule