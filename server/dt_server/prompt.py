"""Chat messages for the LLM translator and parsing of its JSON reply."""
import json

from dt_contract.models import Glossary

SYSTEM = (
    "You are an expert English-to-Thai translator for on-screen text from games and apps. "
    "Translate each numbered line into natural Thai, keeping its meaning and tone. "
    "Reply with JSON only, no other text."
)


def build_messages(lines: list[str], context: list[str], glossary: Glossary | None) -> list[dict]:
    system = SYSTEM
    text = "\n".join(lines + context).lower()
    used = [f"{en} = {th}" for en, th in (glossary.terms.items() if glossary else []) if en.lower() in text]
    if used:
        system += "\nUse these glossary terms exactly:\n" + "\n".join(used)
    user = ""
    if context:
        user += "Previous lines (context only, do not translate):\n" + "\n".join(context) + "\n\n"
    user += "Translate these lines:\n" + "\n".join(f"{i}. {line}" for i, line in enumerate(lines, 1))
    user += f'\n\nReturn {{"t": ["...", ...]}} with exactly {len(lines)} items, one per line, in order.'
    return [{"role": "system", "content": system}, {"role": "user", "content": user}]


def parse_output(raw: str, n: int) -> list[str] | None:
    try:
        obj, _ = json.JSONDecoder().raw_decode(raw, raw.index("{"))
        t = obj["t"]
    except (ValueError, KeyError, TypeError, RecursionError):
        return None
    if isinstance(t, list) and len(t) == n and all(isinstance(s, str) for s in t):
        return t
    return None
