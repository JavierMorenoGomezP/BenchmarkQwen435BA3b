"""Phase 5 Part 1Bis · Check xhigh on five fresh blocks with mandatory cases."""

from . import phase5_tasks
from .phase5_tasks import Trial, MANDATORY

BIS = "1bis"


def trials():
    for block in range(1, 6):
        for i, size in enumerate((8, 24, 48)):
            for j, task in enumerate(phase5_tasks.TASKS):
                # Fifteen consecutive regression seeds cycle through all four operators.
                seed = 560000 + j*100 + 3*(block-1) + i
                yield Trial(BIS, block, task, seed, size, "xhigh")


def block_score(rows):
    exact = sum(r["correct"] for r in rows)
    mandatory = sum(r["correct"] for r in rows if r["trial"]["task"] in MANDATORY)
    return dict(exact=exact, mandatory=mandatory, passed=len(rows) == 12 and exact >= 10 and mandatory == 6)


def summarize(rows, summary):
    blocks = [block_score(rows[i:i+12]) for i in range(0, len(rows), 12)]
    passed = len(blocks) == 5 and all(b["passed"] for b in blocks)
    return dict(summary, blocks=blocks, winner="xhigh" if passed else None)
