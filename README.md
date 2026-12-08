# SQL Batch Change Reconciliation

A product feed may contain valid updates alongside duplicate identifiers, stale revisions and incorrect prices or quantities. Applying the entire feed without checking those conditions can overwrite newer records or introduce invalid data. This project stages incoming CSV batches in SQLite, records a decision for every row and applies valid changes within a transaction.

![Batch reconciliation overview](docs/screenshots/desktop-overview.jpg)

[Download the interactive report](docs/report.html) using GitHub's download raw file option, then open it in a browser. The report is read-only and uses the results of an actual SQLite execution.

## Batch results

Two synthetic input files contain 20 requested changes to an initial six-product inventory.

| Batch | Received | Applied | Rejected | Unchanged |
| --- | ---: | ---: | ---: | ---: |
| [001](data/batch_001.csv) | 12 | 4 | 7 | 1 |
| [002](data/batch_002.csv) | 8 | 4 | 3 | 1 |
| Total | 20 | 8 | 10 | 2 |

The final master contains eight products and 99 units, compared with six products and 91 units initially. The deliberately invalid input is used to test rejection behaviour; the rejection rate is not an estimate of operational data quality.

## Row decisions and lineage

![Rejected row showing submitted values and unchanged stored records](docs/screenshots/desktop-ledger.jpg)

Each staged row retains its normalised input text, row number, batch identifier and a recorded decision. The file hash identifies the exact original CSV bytes. The change ledger links submitted values to before and after product records.

- An insert requires a missing SKU and the correct last revision (zero for a new identifier).
- An update or deletion requires an existing SKU and matching current revision.
- Duplicate SKUs within a batch are rejected together rather than resolved arbitrarily.
- Invalid operations and malformed product values are rejected. An unchanged update does not increment its revision.
- A malformed CSV structure fails the entire batch before any database writes.

A separate revision ledger survives deletion. Product P003 is deleted at revision 1, records revision 2 as its deletion revision, and is recreated at revision 3. An older update carrying revision 1 is therefore rejected.

## Inventory reconciliation

![Initial and final inventory comparison](docs/screenshots/desktop-inventory.jpg)

The schema uses strict SQLite tables, primary and foreign keys and numeric checks. Prices are integer pence. Parameterised INSERT, UPDATE and DELETE statements modify the master table; SELECT queries and the `batch_reconciliation` and `change_ledger` views expose the results.

`BEGIN IMMEDIATE` serialises batch writers. A preview evaluates the same rules and rolls back all writes. A committed batch saves accepted changes and all decisions together; an unexpected SQL failure rolls back the entire transaction. Reusing a batch ID with the same content returns the existing result, while changing the content under an existing ID is rejected.

A preview does not reserve the database state for a later commit: changes made between preview and application may affect the decision.

## Run the demonstration

Requires Python 3.11 (SQLite 3.37 or later) and pytest for testing.

```bash
python -m pip install -r requirements.txt
python -m pytest -q
python pipeline.py
```

Open `results/report.html`. The accompanying `reconciliation.json` contains the underlying results, also available as [the verified demonstration export](docs/reconciliation.json).

## Apply batches to a persistent database

```bash
python pipeline.py --database products.sqlite --init
python pipeline.py --database products.sqlite --batch data/batch_001.csv --batch-id batch_001 --preview
python pipeline.py --database products.sqlite --batch data/batch_001.csv --batch-id batch_001
python pipeline.py --database products.sqlite --batch data/batch_002.csv --batch-id batch_002
```

The CSV schema is defined by the example files: SKU, operation, expected revision, title, price in pence and stock. Delete rows leave the three product fields empty. The CLI prints the batch decisions as JSON; the packaged interactive report covers the fixed demonstration, not arbitrary CLI imports.

## Validation

Ten automated tests cover preview rollback, row-count reconciliation, replay protection, SQL failure atomicity, malformed input, unchanged rejected records, revision protection across deletion and recreation, submitted value retention and persistence across connections. Chromium tests cover batch selection, status filters, row inspection, pagination and responsive layouts at desktop and mobile widths.

[Validated execution](https://github.com/LeonardLeo/sql_dml_and_dql_notebook/actions/runs/48037769876).

The original [SQL Server DML and DQL notebook](DML%20%26%20DQL%20Notebook.ipynb) remains unchanged. The SQLite implementation uses independent synthetic product data. It is a small, local batch-processing demonstration, not a production ingestion service.
