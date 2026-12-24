"""Phase 4 · Strict JSON scoring for the pilot and all three matrices."""

import json

from . import ollama, workload


def score(answer, expected):
    try:
        obj = json.loads(answer, object_pairs_hook=workload.unique_object, parse_constant=ollama.reject_constant)
    except (ValueError, RecursionError):
        obj = None
    if type(next(iter(expected.values()))) is list:
        # Audit export. Reject booleans in integer positions and extra elements.
        def matches(value, target):
            return (type(value) is list and len(value) == len(target)
                    and all(type(v) is type(t) for v, t in zip(value, target)))
        hits = {k: type(obj) is dict and matches(obj.get(k), v) and obj[k] == v for k,v in expected.items()}
        valid = (type(obj) is dict and obj.keys() == expected.keys()
                 and all(matches(obj[k], v) for k,v in expected.items()))
        return dict(correct=valid and all(hits.values()), schema_valid=valid, field_matches=hits,
                    fields_correct=sum(hits.values()), fields_total=len(hits))
    valid = (type(obj) is dict and obj.keys() == expected.keys()
             and all(type(value) is int for value in obj.values()))
    hits = {key: type(obj) is dict and type(obj.get(key)) is int and obj[key] == value
            for key, value in expected.items()}
    return dict(correct=valid and all(hits.values()), schema_valid=valid, field_matches=hits,
                fields_correct=sum(hits.values()), fields_total=len(hits))
