from pathlib import Path

from dt_desktop.winocr import read_lines

FIXTURES = Path(__file__).resolve().parents[2] / "tests" / "fixtures" / "synthetic"


def test_reads_game_dialogue_lines_with_boxes():
    lines = read_lines((FIXTURES / "s003.png").read_bytes())
    texts = [l.text for l in lines]
    assert texts == ["I am so hungry.", "Leave me alone.", "We need more soldiers."]
    for a, b in zip(lines, lines[1:]):
        assert a.box.y < b.box.y and a.box.w > 0 and a.box.h > 0  # top-to-bottom, real boxes


def test_blank_image_has_no_lines():
    import io

    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", (120, 40), "white").save(buf, "PNG")
    assert read_lines(buf.getvalue()) == []
