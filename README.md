# SQL Batch Change Reconciliation

A product feed may contain valid updates alongside stale versions, duplicate identifiers and malformed values. This project uses SQLite to stage incoming CSV changes, classify every row and apply the valid inserts, updates and deletes in a single transaction.

All input records are synthetic. The original SQL Server notebook remains unchanged.

Run with Python 3.11:

```bash
python -m pip install -r requirements.txt
python -m pytest -q
python pipeline.py
```

Open `results/report.html` locally. The reconciliation JSON contains every row decision and its before/after state.
