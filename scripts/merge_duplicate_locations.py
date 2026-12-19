"""One-time cleanup: merge duplicate saved locations so each place has ONE location id.

Why: the same place searched twice used to be saved as two different locations, which split
its prediction history. This repoints predictions / alerts / preferences to the oldest
(lowest id) copy and removes the duplicates.

Usage (from the project root, with the server STOPPED):
    python scripts/merge_duplicate_locations.py            # dry run - only shows the plan
    python scripts/merge_duplicate_locations.py --apply    # back up the DB, then merge
"""
import argparse
import shutil
import sqlite3
import sys
from datetime import datetime
from pathlib import Path

NAME_MATCH_DEG = 0.08  # keep in sync with backend/routes/weather_routes.py
DEFAULT_DB = Path(__file__).resolve().parent.parent / "database" / "health_warning.db"


def find_duplicates(con):
    rows = con.execute("SELECT id, name, latitude, longitude FROM locations ORDER BY id").fetchall()
    merged, plan = set(), []
    for i, (cid, cname, clat, clon) in enumerate(rows):
        if cid in merged:
            continue
        for did, dname, dlat, dlon in rows[i + 1:]:
            if did in merged:
                continue
            same_name = (cname or "").strip().lower() == (dname or "").strip().lower()
            close = abs(clat - dlat) <= NAME_MATCH_DEG and abs(clon - dlon) <= NAME_MATCH_DEG
            if same_name and close:
                plan.append((did, cid, cname))
                merged.add(did)
    return plan


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=str(DEFAULT_DB))
    ap.add_argument("--apply", action="store_true", help="actually modify the database")
    args = ap.parse_args()

    db_path = Path(args.db)
    if not db_path.exists():
        sys.exit(f"Database not found: {db_path}")

    con = sqlite3.connect(db_path)
    plan = find_duplicates(con)
    if not plan:
        print("No duplicate locations found. Nothing to do.")
        return

    print(f"{'Merging' if args.apply else 'Would merge'} {len(plan)} duplicate location(s):")
    for dup, keep, name in plan:
        n = con.execute("SELECT COUNT(*) FROM predictions WHERE location_id=?", (dup,)).fetchone()[0]
        print(f"  #{dup} '{name}' -> #{keep}   ({n} prediction rows move)")

    if not args.apply:
        print("\nDry run only. Re-run with --apply to make the changes.")
        return

    backup = db_path.with_name(f"{db_path.stem}.backup_{datetime.now():%Y%m%d_%H%M%S}{db_path.suffix}")
    shutil.copy2(db_path, backup)
    print(f"\nBackup saved: {backup}")

    with con:  # one transaction: all or nothing
        for dup, keep, _ in plan:
            con.execute("UPDATE predictions SET location_id=? WHERE location_id=?", (keep, dup))
            con.execute("UPDATE alerts SET location_id=? WHERE location_id=?", (keep, dup))
            con.execute("UPDATE user_preferences SET preferred_location_id=? WHERE preferred_location_id=?", (keep, dup))
            con.execute("DELETE FROM locations WHERE id=?", (dup,))
    print("Done. Start the server again and refresh the browser.")


if __name__ == "__main__":
    main()
