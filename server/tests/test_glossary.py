from pathlib import Path

import pytest

from dt_server.glossary import GlossaryNotFound, load_glossary

ROOT = Path(__file__).resolve().parents[2] / "shared" / "glossaries"


def test_glossary_loads():
    assert load_glossary("pgr", ROOT).terms["Lucia"] == "ลูเซีย"
    assert load_glossary(None, ROOT) is None


def test_glossary_missing_raises():
    with pytest.raises(GlossaryNotFound):
        load_glossary("nope", ROOT)


def test_glossary_rejects_traversal():
    with pytest.raises(GlossaryNotFound):
        load_glossary("../x", ROOT)
