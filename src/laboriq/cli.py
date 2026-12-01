"""Command-line tools:  python -m laboriq <command>   (or `laboriq <command>` after pip install -e .)"""
from __future__ import annotations

import argparse
from pathlib import Path

from . import benchmarks, db, greenhouse, ingest, pipeline, scheduler
from .analytics import weekly_counts
from .config import DATA, OCCUPATIONS
from .demo import demo_records
from .forecasting import run_forecasts


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(prog="laboriq", description="LABORIQ labor-market data tools")
    sub = p.add_subparsers(dest="command", required=True)

    sub.add_parser("init-db", help="create the empty tables (in Turso if configured, else local SQLite)")
    sub.add_parser("check-turso", help="test the Turso connection (prints status only, never your keys)")
    sub.add_parser("demo-turso", help="load SYNTHETIC demo data into the real database (Turso) for a demo; refused if real data exists")
    sub.add_parser("clear-demo", help="delete only synthetic demo rows from the real database")

    d = sub.add_parser("demo-db", help="write SYNTHETIC demo data to a separate demo database")
    d.add_argument("--out", default=str(DATA / "demo" / "laboriq_demo.sqlite"))

    a = sub.add_parser("ingest-adzuna", help="collect real postings from Adzuna (needs credentials in .env)")
    a.add_argument("--pages", type=int, default=2, help="pages per search term (default 2)")
    a.add_argument("--terms-per-occupation", type=int, default=1, help="search phrases per occupation (default 1)")
    a.add_argument("--max-days-old", type=int, default=None, help="only postings newer than this many days")
    a.add_argument("--occupation", action="append", choices=list(OCCUPATIONS), help="limit to some occupations")

    g = sub.add_parser("ingest-greenhouse", help="collect Orlando-area tech jobs from the Greenhouse boards listed in data/greenhouse_boards.txt (no key needed)")
    g.add_argument("--boards-file", default=None, help="token list file (default data/greenhouse_boards.txt)")

    dl = sub.add_parser("daily", help="one scheduled collection run over every configured source (Adzuna if keys exist, Greenhouse if boards are listed)")
    dl.add_argument("--max-days-old", type=int, default=3, help="only postings newer than this many days (default 3)")
    dl.add_argument("--pages", type=int, default=2)

    sc = sub.add_parser("schedule", help="show, install or remove the macOS daily schedule")
    sc.add_argument("--hour", type=int, default=7)
    sc.add_argument("--minute", type=int, default=30)
    group = sc.add_mutually_exclusive_group()
    group.add_argument("--install", action="store_true", help="install the daily schedule (needs .env keys first)")
    group.add_argument("--uninstall", action="store_true", help="remove the daily schedule")

    sub.add_parser("rebuild", help="re-clean every archived raw file in data/raw/ into the database")

    o = sub.add_parser("import-oews", help="import a downloaded BLS OEWS metro-area file (.xlsx/.csv)")
    o.add_argument("path")
    o.add_argument("--year", default=None, help="reference year (default: guessed from file name)")

    n = sub.add_parser("import-onet", help="import a downloaded O*NET Skills file (.txt/.xlsx)")
    n.add_argument("path")

    sub.add_parser("summary", help="print forecast status from the real database")
    return p


def _adzuna_configured() -> bool:
    try:
        ingest.get_credentials()
        return True
    except ingest.IngestionError:
        return False


def _sources_configured() -> list:
    """Names of the real data sources that are set up on this computer."""
    found = []
    if _adzuna_configured():
        found.append("adzuna")
    if greenhouse.read_board_tokens():
        found.append("greenhouse")
    return found


def _run_greenhouse(boards_file=None) -> str:
    tokens = greenhouse.read_board_tokens(boards_file)
    records, stats = greenhouse.collect_all(tokens)
    n = db.upsert_postings(pipeline.normalize(records, source="greenhouse"))
    db.log_run("greenhouse", f"boards={stats['boards']}, kept={stats['kept']}", len(records))
    msg = (f"Greenhouse: {stats['boards']} boards, {stats['jobs_seen']:,} jobs seen, {stats['kept']:,} kept "
           f"(Orlando area + tech title); stored/updated {n:,}.")
    if stats["boards_not_found"]:
        msg += f" Boards not found: {', '.join(stats['boards_not_found'])}."
    return msg


def main(argv=None) -> int:
    args = build_parser().parse_args(argv)
    try:
        if args.command == "init-db":
            with db.connect():
                pass
            print(f"Database ready: {db.backend_name()}.")
        elif args.command == "check-turso":
            if not db.turso_configured():
                raise ValueError("Turso is not configured. Set TURSO_DATABASE_URL and TURSO_AUTH_TOKEN in .env "
                                 "(see README). Until then the project uses a local SQLite file.")
            info = db.check_connection()
            print(f"Connected to {info['backend']}: {info['postings']:,} postings stored "
                  f"({info['demo_rows']:,} of them synthetic demo rows).")
        elif args.command == "demo-turso":
            if not db.turso_configured():
                raise ValueError("Turso is not configured; set TURSO_DATABASE_URL and TURSO_AUTH_TOKEN first.")
            n = db.upsert_postings(pipeline.normalize(demo_records(), source="synthetic_demo"), allow_demo=True)
            print(f"Loaded {n:,} SYNTHETIC demo postings into Turso. The dashboard will label them as demo data. "
                  "Remove them later with `python -m laboriq clear-demo`.")
        elif args.command == "clear-demo":
            print(f"Deleted {db.clear_demo_rows():,} synthetic demo rows from {db.backend_name()}. Real rows were not touched.")
        elif args.command == "demo-db":
            df = pipeline.normalize(demo_records(), source="synthetic_demo")
            n = db.upsert_postings(df, args.out)
            print(f"Wrote {n:,} SYNTHETIC demo postings to {args.out}. They are not real job postings.")
        elif args.command == "ingest-adzuna":
            records = ingest.collect_all(occupations=args.occupation, terms_per_occupation=args.terms_per_occupation,
                                         pages=args.pages, max_days_old=args.max_days_old)
            df = pipeline.normalize(records)
            n = db.upsert_postings(df)
            db.log_run("adzuna", f"pages={args.pages}, terms={args.terms_per_occupation}", len(records))
            print(f"Fetched {len(records):,} records; stored {n:,} unique postings in {db.backend_name()}.")
        elif args.command == "ingest-greenhouse":
            print(_run_greenhouse(args.boards_file))
        elif args.command == "daily":
            sources = _sources_configured()
            if not sources:
                raise ValueError("No data source is configured. Add Adzuna keys to .env and/or board tokens to "
                                 "data/greenhouse_boards.txt (see README).")
            lines, failed = [], False
            if "adzuna" in sources:
                try:
                    records = ingest.collect_all(pages=args.pages, max_days_old=args.max_days_old)
                    n = db.upsert_postings(pipeline.normalize(records))
                    db.log_run("adzuna-daily", f"max_days_old={args.max_days_old}, pages={args.pages}", len(records))
                    lines.append(f"Adzuna: fetched {len(records):,}, stored/updated {n:,}.")
                except ingest.IngestionError as exc:   # one failing source must not stop the other
                    lines.append(f"Adzuna FAILED: {exc}"); failed = True
            if "greenhouse" in sources:
                try:
                    lines.append(_run_greenhouse())
                except greenhouse.GreenhouseError as exc:
                    lines.append(f"Greenhouse FAILED: {exc}"); failed = True
            print(f"{db.now_utc()} daily run {'FINISHED WITH ERRORS' if failed else 'OK'}")
            print("\n".join("  " + line for line in lines))
            return 1 if failed else 0
        elif args.command == "schedule":
            if args.uninstall:
                if scheduler.uninstall():
                    print("Daily schedule removed.")
            elif args.install:
                if not _sources_configured():   # do not schedule a job that is certain to fail
                    raise ValueError("Nothing to schedule yet: add Adzuna keys to .env and/or board tokens to "
                                     "data/greenhouse_boards.txt first.")
                path = scheduler.install(args.hour, args.minute)
                print(f"Installed: runs daily at {args.hour:02d}:{args.minute:02d} ({path}). Log: data/logs/daily.log")
            else:
                print(scheduler.build_plist(hour=args.hour, minute=args.minute).decode())
                print("Preview only. Add --install to activate.")
        elif args.command == "rebuild":
            print(f"Loaded {pipeline.rebuild_from_raw():,} postings from data/raw/.")
        elif args.command == "import-oews":
            out = benchmarks.load_oews(args.path, reference_year=args.year)
            print(f"Stored {len(out):,} Orlando OEWS rows.")
        elif args.command == "import-onet":
            out = benchmarks.load_onet_skills(args.path)
            print(f"Stored {len(out):,} O*NET skill rows.")
        elif args.command == "summary":
            df = db.load_postings()
            weekly = weekly_counts(df)
            print(f"{len(df):,} postings, {weekly['week'].nunique()} weekly observations.")
            if not weekly.empty:
                _, _, summary = run_forecasts(weekly)
                print(summary.to_string(index=False))
    except (ingest.IngestionError, greenhouse.GreenhouseError, db.TursoError, ValueError, FileNotFoundError) as exc:
        print(f"Error: {exc}")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
