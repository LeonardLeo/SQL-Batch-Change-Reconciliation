PRAGMA foreign_keys=ON;
CREATE TABLE products(
 sku TEXT PRIMARY KEY, title TEXT NOT NULL CHECK(length(trim(title))>0),
 price_pence INTEGER NOT NULL CHECK(price_pence>0), stock INTEGER NOT NULL CHECK(stock>=0),
 version INTEGER NOT NULL CHECK(version>=1)
) STRICT;
CREATE TABLE batches(
 batch_id TEXT PRIMARY KEY, source_sha256 TEXT NOT NULL, rows_received INTEGER NOT NULL
) STRICT;
CREATE TABLE staging(
 batch_id TEXT NOT NULL REFERENCES batches(batch_id),
 row_no INTEGER NOT NULL, sku TEXT NOT NULL, operation TEXT NOT NULL,
 expected_version TEXT NOT NULL, title TEXT NOT NULL, price_pence TEXT NOT NULL, stock TEXT NOT NULL,
 PRIMARY KEY(batch_id,row_no)
) STRICT;
CREATE TABLE decisions(
 batch_id TEXT NOT NULL, row_no INTEGER NOT NULL,
 status TEXT NOT NULL CHECK(status IN ('applied','rejected','unchanged')),
 reason TEXT NOT NULL, before_json TEXT, after_json TEXT,
 PRIMARY KEY(batch_id,row_no), FOREIGN KEY(batch_id,row_no) REFERENCES staging(batch_id,row_no)
) STRICT;
CREATE VIEW batch_reconciliation AS
SELECT b.batch_id,b.rows_received,count(d.row_no) AS processed,
 sum(CASE WHEN d.status='applied' THEN 1 ELSE 0 END) AS applied,
 sum(CASE WHEN d.status='rejected' THEN 1 ELSE 0 END) AS rejected,
 sum(CASE WHEN d.status='unchanged' THEN 1 ELSE 0 END) AS unchanged
FROM batches b LEFT JOIN decisions d USING(batch_id) GROUP BY b.batch_id,b.rows_received;
CREATE VIEW change_ledger AS
SELECT s.batch_id,s.row_no,s.sku,s.operation,s.expected_version,s.title,s.price_pence,s.stock,d.status,d.reason,d.before_json,d.after_json
FROM staging s JOIN decisions d USING(batch_id,row_no);
INSERT INTO products VALUES
 ('P001','Desk lamp',3200,12,1),('P002','Keyboard',5900,8,1),
 ('P003','Storage box',1800,20,1),('P004','Water bottle',1600,15,1),
 ('P005','Notebook',1200,30,1),('P006','Monitor stand',4500,6,1);
-- Preserve revision history across deletion and subsequent re-creation.
CREATE TABLE product_revisions(sku TEXT PRIMARY KEY, revision INTEGER NOT NULL CHECK(revision>=1)) STRICT;
INSERT INTO product_revisions SELECT sku,version FROM products;
