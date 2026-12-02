"""Export completed MySQL research tables to a new portable SQLite index."""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from src.research_storage import ResearchStore  # noqa: E402


def export(path):
    path = Path(path)
    if path.exists():
        raise FileExistsError(f"Refusing to overwrite {path}")
    source = ResearchStore("mysql")
    target = ResearchStore("sqlite", path)
    counts = {}
    try:
        source.connection.begin()
        with source.connection.cursor() as cursor:
            cursor.execute("SELECT VERSION()")
            version = cursor.fetchone()[0]
            for table in ["research_experiments", "research_runs", "research_trades", "research_aggregates"]:
                cursor.execute(f"SELECT * FROM {table}")
                rows = cursor.fetchall()
                if rows:
                    placeholders = ",".join(["?"] * len(rows[0]))
                    target.connection.executemany(f"INSERT INTO {table} VALUES ({placeholders})", rows)
                counts[table] = len(rows)
        if target.connection.execute("PRAGMA foreign_key_check").fetchall():
            raise RuntimeError("Broken foreign keys")
        target.connection.commit()
        source.connection.commit()
        report = {
            "mysql_version": version,
            "rows_copied": counts,
            "foreign_key_check": "passed",
            "transaction_rollback_tests": "see reports/test_results.txt",
        }
        path.with_name("mysql_validation.json").write_text(json.dumps(report, indent=2))
        print(json.dumps(report, indent=2))
    except Exception:
        source.connection.rollback()
        target.connection.rollback()
        raise
    finally:
        source.close()
        target.close()


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("output", nargs="?", default="reports/pilot/research.db")
    export(parser.parse_args().output)
