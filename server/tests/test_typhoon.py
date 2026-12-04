from dt_contract.models import Glossary
from dt_server.typhoon import build_prompt, translate


def test_prompt_follows_model_card_with_rules():
    g = Glossary(id="pgr", name="PGR", terms={"Lucia": "ลูเซีย"})
    p = build_prompt(["Lucia, wait!", "Hurry."], ["Earlier line."], g)
    assert p.startswith("Translate the following English text into Thai, strictly following the rules below")
    assert 'Translate "Lucia" as "ลูเซีย"' in p and "Earlier line." in p
    assert p.endswith("Source Text:\nLucia, wait!\nHurry.")


def test_one_call_when_line_count_matches():
    calls = []
    out = translate(["A.", "B."], [], None, lambda p: calls.append(p) or "เอ\nบี")
    assert out == ["เอ", "บี"] and len(calls) == 1


def test_falls_back_to_one_call_per_line_on_mismatch():
    replies = iter(["รวมกันบรรทัดเดียว", "เอ", "บี"])
    out = translate(["A.", "B."], [], None, lambda p: next(replies))
    assert out == ["เอ", "บี"]


def test_strips_thinking_block_and_blank_lines():
    out = translate(["A."], [], None, lambda p: "<think>\nhmm\n</think>\n\nเอ\n")
    assert out == ["เอ"]
