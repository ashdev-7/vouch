"""Print the question 7 sheet for session 1: three rules with the code behind them.

Writes .cache/session-1-sheet.html, which stays out of git because it quotes whole GPL functions.
"""

import html
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

from core.harness import source_text, units
from core.sources import ROOT

RULES = [
    (
        "A",
        "invoiceDiscount",
        22,
        "When no payment date is given, the discount is worked out as if the invoice were paid today.",
    ),
    (
        "B",
        "paymentTermDueDate",
        20,
        "For terms with a fixed due day, if the day of the month on the invoice is after the cutoff day, the due date moves one more month.",
    ),
    (
        "C",
        "acctBalance",
        31,
        "An account with a credit sign returns credit minus debit, whatever its account type.",
    ),
]
STYLE = """body{font:16px/1.5 system-ui,sans-serif;max-width:900px;margin:2rem auto;padding:0 1rem;color:#1b1b1b}
section{break-after:page}h1{font-size:1.3rem}.rule{font-size:1.25rem;border-left:4px solid #1f5fa8;padding:.3rem 1rem}
pre{font:12px/1.45 Consolas,monospace;background:#f5f5f3;padding:1rem;white-space:pre-wrap}.answer{margin:1rem 0;font-size:1.1rem}"""


def main() -> None:
    parts = []
    for letter, unit, first, sentence in RULES:
        lines = source_text(units()[unit]["path"]).splitlines()
        shown = "\n".join(f"{i:3}  {t}" for i, t in enumerate(lines, 1) if i >= first and t.strip() != "/")
        parts.append(
            f"<section><h1>Rule {letter} &middot; {unit}</h1><p class=rule>{html.escape(sentence)}</p>"
            "<p class=answer>&#9744; Approve &nbsp; &#9744; Reject &nbsp;&nbsp; Seconds: ______ &nbsp; Why: ____________________</p>"
            f"<pre>{html.escape(shown.expandtabs(4))}</pre></section>"
        )
    parts.append("<p>Code: ADempiere, GPL v2, github.com/adempiere/adempiere</p>")
    target = ROOT / ".cache" / "session-1-sheet.html"
    page = f"<!doctype html><meta charset=utf-8><title>Three rules</title><style>{STYLE}</style>" + "".join(parts)
    target.write_text(page, encoding="utf-8")
    print(target)


if __name__ == "__main__":
    main()
