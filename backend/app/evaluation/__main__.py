"""Évalue le coach sur les mains de test : python -m app.evaluation"""

import argparse
import sys
from datetime import datetime
from decimal import Decimal, InvalidOperation
from pathlib import Path

from sqlalchemy.exc import OperationalError
from sqlalchemy.orm import Session

from app.coach.claude_code import get_client
from app.coach.errors import CoachUnavailable
from app.coach.pricing import PRICES
from app.config import get_settings
from app.db.models import CoachProvider
from app.db.session import get_engine
from app.evaluation.hands import load_cases
from app.evaluation.report import Score, cost, describe_case, progress
from app.evaluation.runner import DatabaseBusy, Result, evaluate, evaluation_database

# Dossier jamais envoyé sur GitHub.
BILLING = {
    CoachProvider.CLAUDE_CODE: "compté dans les limites de l'abonnement",
    CoachProvider.API: "facturé sur la clé API",
}
REPORTS = Path(__file__).resolve().parents[3] / "data" / "evaluations"


def positive(text: str) -> int:
    if (value := int(text)) < 1:
        raise ValueError(text)
    return value


def dollars(text: str) -> Decimal:
    try:
        value = Decimal(text.replace(",", "."))
    except InvalidOperation as error:
        raise ValueError(text) from error
    if not value.is_finite() or value <= 0:
        raise ValueError(text)
    return value


def main() -> int:
    """0 : objectif atteint ; 1 : objectif manqué ; 2 : évaluation impossible ou incomplète."""
    cases = {case.id: case for case in load_cases()}
    parser = argparse.ArgumentParser(
        prog="python -m app.evaluation",
        description="Évalue le coach sur des mains de test. Consomme l'abonnement ou la clé API.",
    )
    parser.add_argument("--lister", action="store_true", help="affiche les mains, sans l'IA")
    parser.add_argument(
        "--mains", nargs="+", choices=cases, metavar="ID", help="seulement ces mains"
    )
    parser.add_argument("--essais", type=positive, default=3, help="essais par main (3)")
    parser.add_argument("--paralleles", type=positive, default=4, help="essais simultanés (4)")
    parser.add_argument(
        "--budget",
        type=dollars,
        default=Decimal(10),
        metavar="DOLLARS",
        help="ne lance plus rien une fois cette consommation atteinte, au tarif de l'API (10)",
    )
    args = parser.parse_args()
    chosen = [cases[name] for name in dict.fromkeys(args.mains or cases)]
    if args.lister:
        print("\n\n".join(map(describe_case, chosen)))
        return 0

    model = get_settings().coach_model
    if model not in PRICES:
        print(f"Prix de {model} inconnu : le budget ne peut pas être surveillé.", file=sys.stderr)
        return 2
    try:
        with Session(get_engine()) as db:
            client = get_client(db)
    except CoachUnavailable as error:
        print(error, file=sys.stderr)
        return 2
    except OperationalError as error:
        print(f"Base injoignable. Est-elle lancée ? {error.orig}", file=sys.stderr)
        return 2

    REPORTS.mkdir(parents=True, exist_ok=True)
    path = REPORTS / f"{datetime.now():%Y-%m-%d_%H-%M-%S}.jsonl"
    print(
        f"{len(chosen)} main(s), {args.essais} essai(s) chacune, modèle {model}, arrêt après "
        f"l'équivalent de {cost(args.budget)} au tarif de l'API ({BILLING[client.provider]}).",
        flush=True,
    )
    results: list[Result] = []
    try:
        with evaluation_database() as engine, path.open("w", encoding="utf-8") as report:
            for result in evaluate(
                client, engine, chosen, args.essais, args.paralleles, args.budget
            ):
                results.append(result)
                # Tout de suite : un essai fini reste lisible même si la suite échoue.
                report.write(result.model_dump_json() + "\n")
                report.flush()
                print(
                    f"[{len(results)}/{len(chosen) * args.essais}] {progress(result)}", flush=True
                )
    except DatabaseBusy as error:
        path.unlink(missing_ok=True)
        print(error, file=sys.stderr)
        return 2
    except OperationalError as error:
        if results:
            raise
        path.unlink(missing_ok=True)
        print(f"Base injoignable. Est-elle lancée ? {error.orig}", file=sys.stderr)
        return 2
    except KeyboardInterrupt:
        print("\nArrêt demandé.", file=sys.stderr)

    score = Score(chosen, args.essais, results)
    print(f"\n{score.text()}\nDétail complet : {path}")
    if not score.complete:
        return 2
    return 0 if score.reached else 1


if __name__ == "__main__":
    sys.exit(main())
