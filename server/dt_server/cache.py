"""Cache key for one translated line."""
import hashlib


# shortcut: cache ignores context, so a repeated line reuses its first translation; upgrade if it hurts consistency.
def cache_key(line: str, glossary_id: str | None, model_rev: str) -> str:
    return hashlib.sha256("\x1f".join([line, glossary_id or "", model_rev]).encode()).hexdigest()
