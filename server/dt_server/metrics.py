"""Torch-free metrics, importable by the eval script without loading the OCR stack."""


def cer(pred: str, truth: str) -> float:
    """Levenshtein distance / len(truth); 0.0 when both are empty."""
    prev = list(range(len(truth) + 1))
    for i, p in enumerate(pred, 1):
        cur = [i]
        for j, t in enumerate(truth, 1):
            cur.append(min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (p != t)))
        prev = cur
    return prev[-1] / len(truth) if truth else float(bool(pred))
