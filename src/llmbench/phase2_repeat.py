"""Phase 2 · Repeat the 4K request, then change the question."""

from . import profile


def preview():
    """Keep the passing worker settings and change only the third user message."""
    plan = profile.llama_preview("installed")
    body = plan.pop("body")
    answer = plan.pop("expected_text")
    changed = {**body, "messages": [
        {"role": "user", "content": "What is 27 + 36? Reply with only the integer."}
    ]}
    plan.update(experiment="repeatability", max_chat_requests=3, timeout_seconds=60,
                cases=[
                    {"case": "cold", "body": body, "expected_text": answer},
                    {"case": "warm_same", "body": body, "expected_text": answer},
                    {"case": "warm_changed", "body": changed, "expected_text": "63"},
                ])
    return plan
