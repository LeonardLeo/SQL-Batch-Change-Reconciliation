"""Validate, preview, apply and reconcile synthetic product change batches."""
import argparse
import csv
import hashlib
import io
import json
import re
import sqlite3
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FIELDS = ("sku","operation","expected_version","title","price_pence","stock")


def connect(path=":memory:"):
    db = sqlite3.connect(str(path), isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys=ON")
    db.execute("PRAGMA busy_timeout=5000")
    return db


def initialise(db):
    db.executescript((ROOT/"sql/schema.sql").read_text())


def read_batch(raw):
    reader = csv.DictReader(io.StringIO(raw.decode("utf-8-sig"), newline=""))
    if tuple(reader.fieldnames or ()) != FIELDS:
        raise ValueError("Unexpected CSV header")
    rows = []
    for row in reader:
        if None in row or any(v is None for v in row.values()):
            raise ValueError("Malformed CSV row")
        rows.append({k:row[k].strip() for k in FIELDS})
    if not rows:
        raise ValueError("Empty batch")
    return rows


def inventory(db):
    return [dict(r) for r in db.execute("SELECT * FROM products ORDER BY sku")]


def record(db,sku):
    row = db.execute("SELECT * FROM products WHERE sku=?",(sku,)).fetchone()
    return dict(row) if row else None


def integer(value):
    if not re.fullmatch(r"[0-9]{1,9}",value):
        raise ValueError("Expected non-negative integer")
    return int(value)


def evaluate(db,row,duplicates):
    sku,op=row["sku"],row["operation"]
    before=record(db,sku)
    def reject(reason):
        return "rejected",reason,before,before
    if not re.fullmatch(r"P[0-9]{3}",sku):
        return reject("invalid_sku")
    if duplicates[sku]>1:
        return reject("duplicate_sku_in_batch")
    if op not in ("INSERT","UPDATE","DELETE"):
        return reject("invalid_operation")
    try:
        expected=integer(row["expected_version"])
    except ValueError:
        return reject("invalid_version")
    revision=db.execute("SELECT revision FROM product_revisions WHERE sku=?",(sku,)).fetchone()
    last_revision=revision[0] if revision else 0
    if op=="INSERT" and (before is not None or expected!=last_revision):
        return reject("insert_conflict")
    if op!="INSERT" and before is None:
        return reject("missing_product")
    if op!="INSERT" and before["version"]!=expected:
        return reject("stale_version")
    if op=="DELETE":
        if any(row[k] for k in ("title","price_pence","stock")):
            return reject("unexpected_delete_fields")
        db.execute("DELETE FROM products WHERE sku=? AND version=?",(sku,expected))
        db.execute("UPDATE product_revisions SET revision=revision+1 WHERE sku=?",(sku,))
        return "applied","deleted",before,None
    try:
        price,stock=integer(row["price_pence"]),integer(row["stock"])
        if not row["title"] or len(row["title"])>100 or price==0:
            raise ValueError()
    except ValueError:
        return reject("invalid_product_fields")
    title=row["title"]
    if op=="INSERT":
        db.execute("INSERT INTO products VALUES (?,?,?,?,?)",(sku,title,price,stock,last_revision+1))
        db.execute("INSERT INTO product_revisions VALUES (?,?) ON CONFLICT(sku) DO UPDATE SET revision=excluded.revision",(sku,last_revision+1))
        return "applied","inserted",None,record(db,sku)
    if (title,price,stock)==(before["title"],before["price_pence"],before["stock"]):
        return "unchanged","same_values",before,before
    db.execute("UPDATE products SET title=?,price_pence=?,stock=?,version=version+1 WHERE sku=? AND version=?",
               (title,price,stock,sku,expected))
    db.execute("UPDATE product_revisions SET revision=revision+1 WHERE sku=?",(sku,))
    return "applied","updated",before,record(db,sku)


def batch_result(db,batch_id):
    summary=dict(db.execute("SELECT * FROM batch_reconciliation WHERE batch_id=?",(batch_id,)).fetchone())
    details=[]
    for r in db.execute("SELECT * FROM change_ledger WHERE batch_id=? ORDER BY row_no",(batch_id,)):
        item=dict(r)
        for name in ("before_json","after_json"):
            item[name.removesuffix("_json")]=json.loads(item.pop(name))
        item["submitted"]={k:item.pop(k) for k in ("expected_version","title","price_pence","stock")}
        details.append(item)
    return {"summary":summary,"details":details}


def apply_batch(db,batch_id,raw,preview=False):
    if not re.fullmatch(r"[A-Za-z0-9_-]{1,64}",batch_id):
        raise ValueError("Invalid batch ID")
    rows=read_batch(raw)
    digest=hashlib.sha256(raw).hexdigest()
    db.execute("BEGIN IMMEDIATE")
    try:
        existing=db.execute("SELECT source_sha256 FROM batches WHERE batch_id=?",(batch_id,)).fetchone()
        if existing:
            if existing[0]!=digest:
                raise ValueError("Batch ID already used with different content")
            result=batch_result(db,batch_id)
            db.rollback()
            return result
        db.execute("INSERT INTO batches VALUES (?,?,?)",(batch_id,digest,len(rows)))
        duplicates=Counter(row["sku"] for row in rows)
        for i,row in enumerate(rows,1):
            db.execute("INSERT INTO staging VALUES (?,?,?,?,?,?,?,?)",(batch_id,i,*(row[k] for k in FIELDS)))
            status,reason,before,after=evaluate(db,row,duplicates)
            db.execute("INSERT INTO decisions VALUES (?,?,?,?,?,?)",(batch_id,i,status,reason,json.dumps(before),json.dumps(after)))
        result=batch_result(db,batch_id)
        s=result["summary"]
        assert s["rows_received"]==s["processed"]==s["applied"]+s["rejected"]+s["unchanged"]
        if preview:
            db.rollback()
        else:
            db.commit()
        return result
    except BaseException:
        db.rollback()
        raise


def run(output):
    db=connect()
    initialise(db)
    initial=inventory(db)
    results=[]
    for path in sorted((ROOT/"data").glob("batch_*.csv")):
        raw=path.read_bytes()
        before=inventory(db)
        preview=apply_batch(db,path.stem,raw,preview=True)
        assert inventory(db)==before
        actual=apply_batch(db,path.stem,raw)
        assert actual==preview
        assert apply_batch(db,path.stem,raw)==actual
        results.append(actual)
    data={"synthetic":True,"initial":initial,"final":inventory(db),"batches":results}
    output.mkdir(parents=True,exist_ok=True)
    (output/"reconciliation.json").write_text(json.dumps(data,indent=2)+"\n")
    template=(ROOT/"web/report.html").read_text()
    (output/"report.html").write_text(template.replace("__DATA__",json.dumps(data).replace("<","\\u003c")))
    print("RESULT",json.dumps(data))
    db.close()
    return data


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("--output",type=Path,default=ROOT/"results")
    parser.add_argument("--database",type=Path,help="Persistent demonstration database")
    parser.add_argument("--init",action="store_true",help="Initialise a new database")
    parser.add_argument("--batch",type=Path,help="CSV file to process")
    parser.add_argument("--batch-id",help="Unique identifier for the batch")
    parser.add_argument("--preview",action="store_true",help="Evaluate without committing")
    args=parser.parse_args()
    if args.database is None:
        if args.init or args.batch or args.batch_id or args.preview:
            parser.error("Specify --database for batch operations")
        run(args.output)
    elif args.init:
        if args.database.exists() or args.batch or args.batch_id or args.preview:
            parser.error("Initialisation requires a new database path only")
        with connect(args.database) as db:
            initialise(db)
            db.close()
    elif args.database.is_file() and args.batch and args.batch_id:
        db=connect(args.database)
        try:
            result=apply_batch(db,args.batch_id,args.batch.read_bytes(),preview=args.preview)
            print(json.dumps(result,indent=2))
        finally:
            db.close()
    else:
        parser.error("Provide an existing database, --batch and --batch-id")
