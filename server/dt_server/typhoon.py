"""Plan B translator: typhoon-translate1.5-4b, prompted the way its model card asks.

Pure: the model call comes in as `generate(prompt) -> str` (TyphoonService in modal_app, fakes in tests).
"""
import re
from collections.abc import Callable

from dt_contract.models import Glossary

HEAD = "Translate the following English text into Thai, strictly following the rules below and return only the translated text."


def build_prompt(lines: list[str], context: list[str], glossary: Glossary | None) -> str:
    rules = [f'Translate "{en}" as "{th}".' for en, th in (glossary.terms.items() if glossary else [])]
    rules.append("Keep exactly one translated line per source line, in the same order.")
    if context:
        rules.append("Earlier dialogue, for meaning only (do not translate it): " + " / ".join(context))
    numbered = "\n".join(f"{i}.  {r}" for i, r in enumerate(rules, 1))
    return f"{HEAD}\nRules:\n{numbered}\nSource Text:\n" + "\n".join(lines)


def _lines(reply: str) -> list[str]:
    reply = re.sub(r"<think>.*?</think>", "", reply, flags=re.S)  # Qwen3 base may emit an empty thinking block
    return [line.strip() for line in reply.splitlines() if line.strip()]


def translate(
    lines: list[str], context: list[str], glossary: Glossary | None, generate: Callable[[str], str]
) -> list[str]:
    out = _lines(generate(build_prompt(lines, context, glossary)))
    if len(out) == len(lines):
        return out
    # The model merged or split lines: translate one by one so each overlay box gets its own text.
    return [" ".join(_lines(generate(build_prompt([line], context, glossary)))) or line for line in lines]
