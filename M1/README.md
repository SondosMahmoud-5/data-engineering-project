# DE Project Milestone 1

You need Docker Desktop running and ports 5432 and 8080 free.

```bash
git clone <repository-url>
cd <repository-folder>/M1
docker compose up --build
```

The pipeline cleans the raw data, writes the canonical bars, rejects and metrics to `output/`, loads them into PostgreSQL, and exits.

To look at the data, open http://localhost:8080 and log in to Adminer with system PostgreSQL, server `db`, user `root`, password `root`, database `marketsim`.

To stop: `docker compose down`.

## Important Note 
- The final version of the milestone files are pushed in M1/ folder as required by the "Milestone 1 Description"
- Earlier drafts were moved to archive/ folder with git mv so each file keeps its history showing each team member's commits. 
- go to github then navigate to the repo > archive > click on each file > history > browse history, in order to see the history