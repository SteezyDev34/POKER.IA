"""Présente les mains de test et le résultat d'une évaluation, en texte."""

from collections.abc import Callable, Iterable
from decimal import Decimal

from app.evaluation.grading import TARGET, Grade
from app.evaluation.hands import Basis, Case, load_history
from app.evaluation.runner import Result

MOVES = {
    "fold": "se coucher",
    "check": "checker",
    "call": "payer",
    "bet": "miser",
    "raise": "relancer",
}
ORIGINS = {
    Basis.CERTAIN: "certain",
    Basis.COMPUTED: "calculé contre une range supposée, à confirmer",
    Basis.OPINION: "avis, à confirmer",
}


def moves(names: Iterable[str]) -> str:
    return " ou ".join(MOVES[name] for name in names)


def describe_case(case: Case) -> str:
    """La main et sa réponse attendue."""
    lines = [f"{case.id} · {case.theme} · {case.title}"]
    lines.append(f"  Héros {case.hero}, {case.cards}{_villain(case)}")
    if case.stacks:
        stacks = ", ".join(f"{seat} {stack} bb" for seat, stack in case.stacks.items())
        lines.append(f"  Stacks : {stacks} ; 100 bb pour les autres")
    board = case.board.split()
    shown = [0, 3, 4, 5]
    for cards, street in zip(shown, case.streets, strict=False):
        lines.append(f"  {f'[{" ".join(board[:cards])}] ' if cards else ''}{street}")
    for item in case.expected:
        against = f" ; contre {item.against}" if item.against else ""
        lines.append(f"  Décision {item.decision} : {moves(item.accept)}. {item.why}")
        lines.append(f"    ({ORIGINS[item.basis]}{against})")
    return "\n".join(lines)


def _villain(case: Case) -> str:
    if case.villain is None:
        return ""
    if case.villain_name is None:
        return f" ; adversaire {case.villain}, jamais vu"
    profile = load_history().opponents[case.villain_name].profile
    return f" ; adversaire {case.villain}, {profile}, {case.villain_hands} mains connues"


def progress(result: Result) -> str:
    """Une ligne par essai, dès qu'il est fini."""
    if result.grade is None:
        state = f"échec : {result.error}"
    else:
        good = sum(item.good_move for item in result.grade.decisions)
        state = f"{good}/{len(result.grade.decisions)} bonne(s) recommandation(s)"
        if result.grade.invented_numbers:
            state += f", chiffres inventés : {', '.join(result.grade.invented_numbers)}"
    return f"{result.case_id}, essai {result.attempt} : {state} ({cost(result.cost_usd)})"


def cost(value: Decimal | None) -> str:
    return "inconnue" if value is None else f"{value:.2f} $".replace(".", ",")


class Score:
    """Bilan de tous les essais. Une analyse ratée compte comme des recommandations fausses."""

    def __init__(self, cases: list[Case], attempts: int, results: list[Result]) -> None:
        self.cases = cases
        self.results = [result for result in results if not result.unavailable]
        self.unavailable = [result for result in results if result.unavailable]
        self.wanted = len(cases) * attempts
        self.grades = [result.grade for result in self.results if result.grade]
        expected = {case.id: len(case.expected) for case in cases}
        self.total = sum(expected[result.case_id] for result in self.results)
        self.good = self._count(lambda item: item.good_move)
        self.good_verdicts = self._count(lambda item: item.good_verdict)
        self.invented = sum(len(grade.invented_numbers) for grade in self.grades)
        costs = [result.cost_usd for result in results]
        self.cost = None if None in costs else sum(costs, Decimal(0))

    def _count(self, test: Callable) -> int:
        return sum(test(item) for grade in self.grades for item in grade.decisions)

    @property
    def complete(self) -> bool:
        return len(self.results) == self.wanted

    @property
    def reached(self) -> bool:
        return self.complete and self.good * 100 >= TARGET * self.total and not self.invented

    def text(self) -> str:
        lines = [line for case in self.cases for line in self._case(case)]
        if lines:
            lines = ["À regarder :", *lines, ""]
        failed = len(self.results) - len(self.grades)
        lines += [
            f"Bonnes recommandations : {_part(self.good, self.total)} (objectif : {TARGET} %)",
            f"Chiffres inventés : {self.invented} (objectif : 0)",
            f"Verdicts cohérents : {_part(self.good_verdicts, self.total)}",
            self._check("Sources ou déductions annoncées", lambda grade: grade.sourced),
            self._check("Prudence si l'adversaire est peu connu", lambda grade: grade.cautious),
            self._check("Absence de range signalée", lambda grade: grade.admits_no_range),
            f"Analyses ratées : {failed}",
            f"Consommation, au tarif de l'API : {cost(self.cost)}",
        ]
        if self.unavailable:
            lines.append(
                f"Essais sans réponse de l'IA : {len(self.unavailable)}. "
                f"{self.unavailable[-1].error}"
            )
        if not self.complete:
            lines.append(f"ÉVALUATION INCOMPLÈTE : {len(self.results)} essai(s) sur {self.wanted}.")
        else:
            lines.append("OBJECTIF ATTEINT." if self.reached else "OBJECTIF NON ATTEINT.")
        return "\n".join(lines)

    def _check(self, label: str, value: Callable[[Grade], bool | None]) -> str:
        found = [answer for grade in self.grades if (answer := value(grade)) is not None]
        return f"{label} : {_part(sum(found), len(found))}"

    def _case(self, case: Case) -> list[str]:
        """Ce qui n'allait pas sur une main, avec les mots du coach pour en juger."""
        lines = []
        for result in sorted(self.results, key=lambda result: result.attempt):
            if result.case_id != case.id:
                continue
            start = f"  {case.id}, essai {result.attempt}"
            if result.grade is None:
                lines.append(f"{start} : analyse ratée. {result.error}")
                continue
            for item in result.grade.decisions:
                if not item.good_move or not item.good_verdict:
                    lines += [
                        f"{start}, décision {item.decision} ({item.street}) : attendu "
                        f"{moves(item.accept)} ({ORIGINS[item.basis]}), joué "
                        f"{moves([item.played])}, conseillé {moves([item.recommended])}, verdict "
                        f"« {item.verdict} »",
                        f"    Coach : {item.explanation}",
                    ]
            if result.grade.invented_numbers:
                numbers = ", ".join(result.grade.invented_numbers)
                lines.append(f"{start} : chiffres sans source : {numbers}")
            if not result.grade.sourced:
                lines.append(f"{start} : source citée de mémoire ou absente")
            if result.grade.cautious is False:
                lines.append(f"{start} : ne dit pas que l'adversaire est peu connu")
            if result.grade.admits_no_range is False:
                lines.append(f"{start} : ne dit pas que la range de référence manque")
        return lines


def _part(count: int, total: int) -> str:
    return f"{count}/{total}, soit {100 * count / total:.0f} %" if total else "aucun cas"
