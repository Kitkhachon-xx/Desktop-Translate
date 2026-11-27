"""Load a glossary JSON file by id."""
import re
from pathlib import Path

from dt_contract.models import Glossary


class GlossaryNotFound(KeyError):
    pass


def load_glossary(glossary_id: str | None, root: Path) -> Glossary | None:
    if glossary_id is None:
        return None
    path = root / f"{glossary_id}.json"
    # The id pattern blocks path traversal ("../x") before we touch the filesystem.
    if not re.fullmatch(r"[a-z0-9_-]{1,40}", glossary_id) or not path.is_file():
        raise GlossaryNotFound(glossary_id)
    return Glossary.model_validate_json(path.read_text(encoding="utf-8"))
