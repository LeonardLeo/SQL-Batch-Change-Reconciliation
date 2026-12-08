import sqlite3
import pytest
from pipeline import connect,initialise,inventory,apply_batch,ROOT,read_batch

@pytest.fixture
def db():
    db=connect()
    initialise(db)
    yield db
    db.close()

def raw(n):
    return (ROOT/"data"/f"batch_{n:03}.csv").read_bytes()

def test_preview_no_persistence(db):
    before=inventory(db)
    preview=apply_batch(db,"one",raw(1),preview=True)
    assert inventory(db)==before
    assert db.execute("SELECT count(*) FROM batches").fetchone()[0]==0
    assert preview==apply_batch(db,"one",raw(1))

def test_batch_one(db):
    s=apply_batch(db,"one",raw(1))
    assert s["summary"]==dict(batch_id="one",rows_received=12,processed=12,applied=4,rejected=7,unchanged=1)
    assert [d["reason"] for d in s["details"]].count("duplicate_sku_in_batch")==2
    assert {r["sku"] for r in inventory(db)}=={"P001","P002","P004","P005","P006","P007","P010"}

def test_batch_two_and_replay(db):
    apply_batch(db,"one",raw(1))
    s=apply_batch(db,"two",raw(2))
    assert s["summary"]["applied"]==4
    assert s["summary"]["rejected"]==3
    assert s["summary"]["unchanged"]==1
    before=inventory(db)
    assert apply_batch(db,"two",raw(2))==s
    assert inventory(db)==before
    with pytest.raises(ValueError,match="different content"):
        apply_batch(db,"two",raw(1))
    assert inventory(db)==before

def test_failed_sql_rolls_back_whole_batch(db):
    before=inventory(db)
    db.execute("""CREATE TRIGGER fail_batch BEFORE INSERT ON decisions
      WHEN NEW.row_no=3 BEGIN SELECT RAISE(ABORT,'test failure'); END""")
    with pytest.raises(sqlite3.IntegrityError):
        apply_batch(db,"one",raw(1))
    assert inventory(db)==before
    assert db.execute("SELECT count(*) FROM staging").fetchone()[0]==0

def test_malformed_and_empty_files(db):
    for content in [b"wrong,header\na,b\n",b"sku,operation,expected_version,title,price_pence,stock\n",b"sku,operation,expected_version,title,price_pence,stock\nP001,UPDATE\n"]:
        with pytest.raises(ValueError):
            apply_batch(db,"one",content)
    assert db.execute("SELECT count(*) FROM batches").fetchone()[0]==0

def test_rejects_leave_rows_unchanged(db):
    s=apply_batch(db,"one",raw(1))
    for d in s["details"]:
        if d["status"]!="applied":
            assert d["before"]==d["after"]
    assert next(r for r in inventory(db) if r["sku"]=="P005")["version"]==1

def test_version_and_deleted_row(db):
    apply_batch(db,"one",raw(1))
    s=apply_batch(db,"two",raw(2))
    assert s["details"][0]["before"]["version"]==2
    assert s["details"][0]["after"]["version"]==3
    assert s["details"][1]["after"] is None
    assert s["details"][4]["reason"]=="stale_version"

def test_recreation_never_reuses_revision(db):
    apply_batch(db,"one",raw(1))
    apply_batch(db,"two",raw(2))
    product=next(r for r in inventory(db) if r["sku"]=="P003")
    assert product["version"]==3
    stale=b"sku,operation,expected_version,title,price_pence,stock\nP003,UPDATE,1,Storage box,2000,10\n"
    assert apply_batch(db,"stale",stale)["details"][0]["reason"]=="stale_version"
    assert db.execute("SELECT count(*) FROM products p JOIN product_revisions r USING(sku) WHERE p.version!=r.revision").fetchone()[0]==0

def test_submitted_values_retained(db):
    result=apply_batch(db,"one",raw(1))
    row=result["details"][4]
    assert row["submitted"]["stock"]=="-2"
    assert row["before"]==row["after"]


def test_persistent_database(tmp_path):
    file=tmp_path/"products.sqlite"
    db=connect(file)
    initialise(db)
    apply_batch(db,"one",raw(1))
    db.close()
    db=connect(file)
    try:
        s=apply_batch(db,"two",raw(2),preview=True)
        assert db.execute("SELECT count(*) FROM batches").fetchone()[0]==1
        assert apply_batch(db,"two",raw(2))==s
        assert len(inventory(db))==8
    finally:
        db.close()
