"""Phase 5 Part 1 · Score paired reasoning policies and shuffled exports."""

from statistics import median

from . import phase5_tasks
from .phase5_tasks import Trial, BUDGET, MANDATORY


def trials():
    for block in range(1, 6):
        for i, size in enumerate((8, 24, 48)):
            for j, task in enumerate(phase5_tasks.TASKS):
                seed = 510000 + 100*block + 10*i + j
                order = ("low", "xhigh") if (block+i+j) % 2 else ("xhigh", "low")
                for effort in order:
                    yield Trial(1, block, task, seed, size, effort)
        for i, size in enumerate((8, 24, 40)):
            yield Trial(1, block, "audit", 530000 + 10*block + i, size, "low")


def summarize(rows, summary):
    exports = [r for r in rows if r["trial"]["task"] == "audit"]
    summary["exports"] = dict(exact=sum(r["correct"] for r in exports), n=len(exports),
                              qualified=len(exports) == 15 and all(r["correct"] for r in exports))
    profiles = {}
    common = None
    for effort in BUDGET:
        group = [r for r in rows if r["trial"]["effort"] == effort and r["trial"]["task"] != "audit"]
        scores = []
        for block in range(1, 6):
            sample = [r for r in group if r["trial"]["block"] == block]
            scores.append(dict(exact=sum(r["correct"] for r in sample),
                               mandatory=sum(r["correct"] for r in sample if r["trial"]["task"] in MANDATORY)))
        times = {r["prompt_sha256"]: r["chats"][0]["elapsed_s"] for r in group if r["correct"]}
        common = set(times) if common is None else common.intersection(times)
        by_task = {task: sum(r["correct"] for r in group if r["trial"]["task"] == task)
                   for task in phase5_tasks.TASKS}
        profiles[effort] = dict(blocks=scores, by_task=by_task, times=times, exact=sum(b["exact"] for b in scores),
                                qualified=all(b["exact"] >= 10 and b["mandatory"] == 6 for b in scores))
    for profile in profiles.values():
        times = profile.pop("times")
        profile["paired_median_s"] = median(times[k] for k in common) if common else None
    eligible = [e for e, p in profiles.items() if p["qualified"]]
    if len(eligible) == 2 and not common:
        raise RuntimeError("Missing paired controls")
    summary.update(profiles=profiles, paired_exact=len(common),
                   winner=min(eligible, key=lambda e: profiles[e]["paired_median_s"]) if eligible else None)
    return summary
