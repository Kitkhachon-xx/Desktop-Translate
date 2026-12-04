from PySide6.QtCore import QRect

from dt_desktop import __main__ as app_mod
from dt_desktop.client import Translator


class FakeTranslator(Translator):
    def __init__(self):
        super().__init__(http=None, token="t", glossary_id=None)


def make_app(qapp, monkeypatch):
    monkeypatch.setattr(app_mod.Hotkeys, "start", lambda self: None)  # no global hotkeys in tests
    monkeypatch.setattr(app_mod.Hotkeys, "set_esc", lambda self, on: None)
    a = app_mod.App(FakeTranslator())
    a.translations = []
    monkeypatch.setattr(a, "translate", lambda: a.translations.append(a.region))
    return a


def test_ctrl_alt_t_opens_crop_even_with_a_remembered_region(qapp, monkeypatch):
    a = make_app(qapp, monkeypatch)
    a.region = QRect(0, 0, 50, 20)  # first crop already done, then Esc
    a.on_hotkey("crop")
    assert a.selector.isVisible() and a.translations == []
    a.selector.hide()


def test_ctrl_alt_r_repeats_last_region_or_crops_when_none(qapp, monkeypatch):
    a = make_app(qapp, monkeypatch)
    a.on_hotkey("repeat")
    assert a.selector.isVisible() and a.translations == []  # nothing to repeat yet
    a.selector.hide()
    a.region = QRect(1, 2, 30, 10)
    a.on_hotkey("repeat")
    assert a.translations == [QRect(1, 2, 30, 10)] and not a.selector.isVisible()


def test_new_crop_keeps_dialogue_context(qapp, monkeypatch):
    a = make_app(qapp, monkeypatch)
    a.translator.context.extend(["Earlier line."])
    a.on_selected(QRect(0, 0, 10, 10))
    assert list(a.translator.context) == ["Earlier line."] and a.translations == [QRect(0, 0, 10, 10)]
