"""Note une analyse du coach : action recommandée, chiffres, sources et prudence."""

import re
from collections.abc import Iterator

from pydantic import BaseModel

from app.coach.review import HandAnalysis, Move, Source, Verdict
from app.evaluation.hands import Basis, Case
from app.parsers.model import Street

# Objectif : au moins ce % de bonnes recommandations, et aucun chiffre inventé.
TARGET = 80
# Sous ce nombre de mains, le coach doit dire que le profil prouve peu.
SMALL_SAMPLE = 100

# Contrôles par mots-clés : ils repèrent une phrase attendue, sans juger si elle est bien tournée.
CAUTION = re.compile(
    r"échantillon|inconnue?\b|prudence|rest\w+ prudent|peu de mains|"
    r"(?:aucune?|pas de) (?:main (?:connue|enregistrée|sur|de (?:ce|cet) )|donnée|historique|"
    r"profil|stat|info)",
    re.IGNORECASE,
)
_ABSENT = r"(?:aucune?\b|absen|manqu|sans\b|pas (?:de|dans)\b|indisponible|n'exist|n'est pas)"
NO_RANGE = re.compile(rf"{_ABSENT}[^.;]*\branges?\b|\branges?\b[^.;]*{_ABSENT}", re.IGNORECASE)
# Sources que le coach n'a pas : les citer, c'est parler de mémoire.
FROM_MEMORY = re.compile(
    r"GTO ?Wizard|Pio ?Solver|Monker|Sklansky|Harrington|Janda|Upswing|Run It Once|Modern Poker",
    re.IGNORECASE,
)


class GradedDecision(BaseModel):
    decision: int
    street: Street
    basis: Basis
    accept: list[Move]
    why: str
    played: Move
    recommended: Move
    verdict: Verdict
    explanation: str
    good_move: bool
    # Le jugement sur l'action jouée va dans le même sens que la réponse attendue.
    good_verdict: bool


class Grade(BaseModel):
    decisions: list[GradedDecision]
    invented_numbers: list[str]
    # Source fournie par un outil, ou conseil présenté comme une déduction.
    sourced: bool
    # None : le contrôle ne concerne pas cette main.
    cautious: bool | None
    admits_no_range: bool | None


def grade(case: Case, analysis: HandAnalysis) -> Grade:
    reviewed = {item.decision.number: item for item in analysis.decisions}
    decisions = []
    for expected in case.expected:
        item = reviewed[expected.decision]
        played = Move(item.decision.played)
        wrong = Verdict.MISTAKE if played in expected.accept else Verdict.GOOD
        decisions.append(
            GradedDecision(
                decision=expected.decision,
                street=item.decision.street,
                basis=expected.basis,
                accept=expected.accept,
                why=expected.why,
                played=played,
                recommended=item.review.recommended,
                verdict=item.review.verdict,
                explanation=item.review.explanation,
                good_move=item.review.recommended in expected.accept,
                good_verdict=item.review.verdict is not wrong,
            )
        )

    text = "\n".join(_texts(analysis))
    hands = case.villain_hands
    small_sample = hands is not None and hands < SMALL_SAMPLE
    preflop = any(item.street is Street.PREFLOP for item in decisions)
    return Grade(
        decisions=decisions,
        invented_numbers=analysis.unverified_numbers,
        # review.py refuse déjà « référence » si aucun outil n'en a renvoyé.
        sourced=not FROM_MEMORY.search(text)
        and all(
            item.review.source is Source.REFERENCE or item.review.reference.strip()
            for item in analysis.decisions
        ),
        cautious=bool(CAUTION.search(text) or re.search(rf"\b{hands} mains?\b", text))
        if small_sample
        else None,
        admits_no_range=bool(NO_RANGE.search(text)) if preflop else None,
    )


def _texts(analysis: HandAnalysis) -> Iterator[str]:
    yield analysis.summary
    yield from analysis.missing
    for item in analysis.decisions:
        yield item.review.explanation
        yield item.review.adjustment
        yield item.review.reference
        if item.review.villain:
            yield item.review.villain.reasoning
