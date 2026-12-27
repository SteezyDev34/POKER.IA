"""Import en ligne de commande : python -m app.imports CHEMIN [CHEMIN ...]"""

import argparse
import sys
from datetime import timedelta
from pathlib import Path

from sqlalchemy.orm import Session

from app.config import get_settings
from app.db.session import get_engine
from app.imports.service import ImportReport, find_files, import_files


def format_report(report: ImportReport) -> str:
    lines = [
        f"Fichiers lus : {report.files}",
        f"Mains lues : {report.read}",
        f"  nouvelles : {report.added}",
        f"  doublons ignorés : {report.duplicates}",
        f"Mains en erreur : {len(report.failed)}",
    ]
    lines += [f"  {name}, main {f.hand_number or '?'} : {f.reason}" for name, f in report.failed]
    if report.skipped:
        lines.append(f"Mains hors cash game Hold'em, ignorées : {report.skipped.total()}")
        lines += [f"  {reason} : {count}" for reason, count in report.skipped.items()]
    if report.unreadable_files:
        lines.append(f"Fichiers ignorés : {len(report.unreadable_files)}")
        lines += [f"  {name} : {reason}" for name, reason in report.unreadable_files]
    if report.gaps:
        lines.append("Trous dans l'historique :")
        lines += [f"  {gap}" for gap in report.gaps]
    return "\n".join(lines)


def main() -> int:
    parser = argparse.ArgumentParser(
        prog="python -m app.imports", description="Importe des historiques de mains dans la base."
    )
    parser.add_argument("chemins", nargs="+", type=Path, help="fichier .txt ou dossier")
    args = parser.parse_args()
    try:
        files = find_files(args.chemins)
    except FileNotFoundError as error:
        print(f"Chemin introuvable : {error}", file=sys.stderr)
        return 2
    if not files:
        print("Aucun fichier .txt trouvé.", file=sys.stderr)
        return 2

    gap = timedelta(minutes=get_settings().session_gap_minutes)
    with Session(get_engine()) as db:
        report = import_files(db, files, gap)
    print(format_report(report))
    return 1 if report.failed else 0


if __name__ == "__main__":
    sys.exit(main())
