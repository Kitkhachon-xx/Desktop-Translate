from dt_contract.models import Glossary
from dt_server.prompt import build_messages, parse_output

GLOSSARY = Glossary(id="pgr", name="PGR", terms={"Lucia": "ลูเซีย", "Construct": "คอนสตรัค", "Punishing": "พันนิชชิ่ง"})


def test_parse_ok():
    assert parse_output('{"t":["ก","ข"]}', 2) == ["ก", "ข"]


def test_parse_wrong_count():
    assert parse_output('{"t":["ก","ข"]}', 3) is None


def test_parse_garbage():
    assert parse_output("sorry", 1) is None


def test_parse_with_prefix_text():
    assert parse_output('Here: {"t":["ก"]}', 1) == ["ก"]


def test_parse_rejects_non_strings():
    assert parse_output('{"t":[1]}', 1) is None


def test_messages_include_only_used_terms():
    system = build_messages(["lucia attacks!"], ["A construct appears"], GLOSSARY)[0]["content"]
    assert "Lucia = ลูเซีย" in system and "Construct = คอนสตรัค" in system
    assert "Punishing" not in system


def test_messages_number_lines():
    msgs = build_messages(["Hello", "Bye"], ["Earlier line"], None)
    user = msgs[-1]["content"]
    assert [m["role"] for m in msgs] == ["system", "user"]
    assert "1. Hello\n2. Bye" in user and "Earlier line" in user and "exactly 2 items" in user


def test_parse_deep_nesting():
    assert parse_output('{"t":' + "[" * 100000, 1) is None
