"""Run this FIRST on your laptop to prove the database works:   python check_setup.py

It uses whatever DATABASE_URL points to (your Neon database), creates the tables, saves a test
paper, reads it back, checks that the database refuses duplicates and bad values, then removes
the test data. Nothing from the test stays behind.
"""
import hashlib
import os
import sys

from config import Config
from db import Database, IntegrityViolation
import store

TEST_CODE = "ZZSETUPTEST01"
PDF = b"%PDF-1.4\n% setup test file\n" + bytes(range(256)) * 4   # includes every byte value


def ok(msg):
    print(f"  OK    {msg}")


def fail(msg):
    print(f"  FAIL  {msg}")
    sys.exit(1)


def cleanup(db):
    with db.session() as c:
        for row in c.run("SELECT id FROM papers WHERE subject_code = ?", (TEST_CODE,)):
            store.delete_paper(c, row["id"])
        c.run("DELETE FROM upload_log WHERE ip_hash = ?", ("setup-test",))


def main():
    url = Config.DATABASE_URL
    print("Database:", "Postgres (DATABASE_URL)" if url else f"local SQLite file ({Config.SQLITE_PATH}) - set DATABASE_URL to test Neon")
    db = Database(url, Config.SQLITE_PATH)
    try:
        with db.session() as c:
            row = c.one("SELECT version() AS v") if db.is_pg else c.one("SELECT sqlite_version() AS v")
        ok(f"connected ({row['v'][:60]})")
    except Exception as exc:
        fail(f"could not connect: {exc}")

    db.init_schema()
    ok("tables created / already present")
    cleanup(db)

    fields = {"branch": "IT", "semester": 3, "subject_code": TEST_CODE, "subject_name": "Setup Test",
              "exam_type": "MSE1", "season": "WINTER", "exam_year": 2099, "pages": 1}
    digest = hashlib.sha256(PDF).hexdigest()
    try:
        with db.session() as c:
            pid = store.insert_paper(c, fields, PDF, digest)
        ok("saved a test paper")
        with db.session() as c:
            back = store.paper_file(c, pid)
            found = store.search_papers(c, "setup test")
            under_score = store.search_papers(c, "setup_test")
        if back != PDF:
            fail("the saved file did not come back identical")
        ok("the file came back byte-for-byte identical")
        if not any(p["id"] == pid for p in found):
            fail("search did not find the test paper")
        ok("search works")
        if under_score:
            fail("search treated '_' as a wildcard")
        ok("search handles special characters safely")

        for label, bad_fields, bad_hash in [
            ("same course + exam + season + year", fields, "other-hash-1"),
            ("same file twice", dict(fields, exam_type="ESE"), digest),
            ("invalid exam name", dict(fields, exam_type="MSE9", exam_year=2098), "other-hash-2"),
            ("invalid semester", dict(fields, semester=12, exam_year=2097), "other-hash-3"),
        ]:
            try:
                with db.session() as c:
                    store.insert_paper(c, bad_fields, PDF, bad_hash)
            except IntegrityViolation:
                ok(f"database refuses: {label}")
            else:
                fail(f"database accepted: {label}")

        with db.session() as c:
            n = c.one("SELECT COUNT(*) AS n FROM papers WHERE subject_code = ?", (TEST_CODE,))["n"]
        if n != 1:
            fail(f"expected exactly 1 test paper, found {n}")
        ok("no half-saved or duplicate rows")
    finally:
        cleanup(db)
    with db.session() as c:
        left = c.one("SELECT COUNT(*) AS n FROM papers WHERE subject_code = ?", (TEST_CODE,))["n"]
        total = store.total_papers(c)
    if left:
        fail("test data was not removed")
    ok(f"test data removed (the library now has {total} real papers)")
    print("\nAll good. The database is ready.")


if __name__ == "__main__":
    main()
