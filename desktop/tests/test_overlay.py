import pytest
from PySide6.QtCore import QRect
from PySide6.QtGui import QFont, QFontMetrics

from dt_contract.models import Box, OcrLine, ScreenResponse
from dt_desktop.overlay import MIN_PX, Overlay, fit_font, to_logical


@pytest.mark.parametrize("dpr,expected", [
    (1.0, (30, 60, 90, 120)), (1.5, (20, 40, 60, 80)), (2.0, (15, 30, 45, 60)),
])
def test_physical_box_maps_to_logical(dpr, expected):
    r = to_logical(Box(x=30, y=60, w=90, h=120), dpr)
    assert (r.x(), r.y(), r.width(), r.height()) == expected


def test_boxes_stay_region_relative():
    # The overlay window sits on the region, so its offset never enters the box math.
    assert to_logical(Box(x=0, y=0, w=10, h=10), 2.0).topLeft().toTuple() == (0, 0)


def fits(font: QFont, text: str, rect: QRect) -> bool:
    from PySide6.QtCore import Qt
    br = QFontMetrics(font).boundingRect(rect, Qt.TextWordWrap, text)
    return br.width() <= rect.width() and br.height() <= rect.height()


def test_fit_font_fits_and_wraps(qapp):
    rect = QRect(0, 0, 200, 60)
    font = fit_font("สวัสดีครับ ยินดีที่ได้รู้จัก", rect)
    assert font.pixelSize() > MIN_PX
    assert fits(font, "สวัสดีครับ ยินดีที่ได้รู้จัก", rect)


def test_fit_font_never_below_minimum(qapp):
    assert fit_font("ยาวมาก " * 200, QRect(0, 0, 20, 5)).pixelSize() == MIN_PX


def test_overlay_renders_fake_response(qapp):
    resp = ScreenResponse(
        lines=[OcrLine(box=Box(x=10, y=10, w=300, h=60), text="HELLO", confidence=1.0)],
        translations=["สวัสดี"], elapsed_ms=0,
    )
    o = Overlay()
    o.show_result(QRect(100, 100, 200, 80), 1.5, resp)
    img = o.grab().toImage()
    assert not img.isNull()
    assert img.pixelColor(10, 10).lightness() > 200  # filled box over the line
    o.hide()
