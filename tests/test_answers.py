"""An agent's answer that says "no effect" is compared with the results that are known already."""

from decimal import Decimal

from ai.investigate import Program, objection
from ai.schemas import Cite, RuleOut
from core.judge import Outcome
from tests.test_judge import HARNESS, TODAY


def answer(expect: str) -> RuleOut:
    cite = Cite(start=1, end=1, quote="RETURN amount;")
    return RuleOut(title="t", kind="condition", when="true", target="result", expect=expect, cites=[cite])


def known(flag: str, amount: int, result: int) -> tuple[dict, Outcome]:
    env = {"amount": Decimal(amount), "paid": TODAY, "flag": flag}
    return env, Outcome("ok", {"result": Decimal(result)})


def test_no_effect_is_refused_if_two_known_results_differ():
    history = [known("N", 10, 0), known("N", 60, 60), known("Y", 10, 0)]
    program = Program(HARNESS, "RETURN amount;", TODAY, lambda env: None, history)
    assert objection(answer("unaffected_by(flag)"), [], program) is None
    refused = objection(answer("unaffected_by(amount)"), [], program)
    assert refused.startswith("Wrong: amount does change the result") and "60" in refused
