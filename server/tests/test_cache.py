from dt_server.cache import cache_key


def test_cache_key_stable_and_distinct():
    k = cache_key("Hello", "pgr", "rev1")
    assert k == cache_key("Hello", "pgr", "rev1") and len(k) == 64
    assert len({k, cache_key("Hello", None, "rev1"), cache_key("Hello", "pgr", "rev2"), cache_key("Bye", "pgr", "rev1")}) == 4
