"""The terminal scene: frames fit the screen exactly, use only glyphs Terminal's font has, show the
setup's progress, and anything that isn't a terminal gets plain lines."""
import importlib.util
import io
from contextlib import redirect_stdout
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def _scene():
    spec = importlib.util.spec_from_file_location("optic_cli_scene", ROOT / "cli_scene.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


cs = _scene()
INFO = {"label": "First-impressions model", "got": 1.5e9, "total": 3e9, "elapsed": 125}


def _glyph_ok(ch):
    # printable ASCII, box drawing and block elements: all in SF Mono and every common terminal font
    o = ord(ch)
    return len(ch) == 1 and (0x20 <= o < 0x7F or 0x2500 <= o <= 0x259F)


def _check_grid(grid, cols, rows):
    assert len(grid) == rows
    for row in grid:
        assert len(row) == cols
        for cell in row:
            ch, fg, bg, bold = cell
            assert _glyph_ok(ch), repr(ch)
            assert bold in (0, 1)


def _text(grid):
    return "\n".join("".join(c[0] for c in row) for row in grid)


def test_frames_fill_the_screen_exactly():
    for cols, rows in ((64, 22), (80, 24), (100, 32), (120, 30), (203, 61)):
        sc = cs.Scene(cols, rows)
        for t in (0.0, 0.5, 1.2, 4.0, 9.0, 31.0):
            _check_grid(sc.render(t, INFO, "busy"), cols, rows)
        _check_grid(sc.render(32.0, {"label": "Local model ready"}, "done"), cols, rows)
        _check_grid(sc.render(33.0, {"label": "Setup failed"}, "failed"), cols, rows)


def test_window_shows_the_step_and_progress():
    grid = cs.snapshot(120, 30, 20.0, INFO, woven=True)
    text = _text(grid)
    assert "Optic Setup" in text and "First-impressions model" in text
    assert "1.5 of 3 GB" in text and "2:05" in text
    assert text.count("▊") == 22                      # half of the 44-segment bar
    done = _text(cs.snapshot(120, 30, 20.0, {"label": "Local model ready", "elapsed": 61}, state="done", woven=True))
    assert "Local model ready" in done and "GB" not in done and done.count("▊") == 44


def test_picture_is_white_on_rust_with_a_black_shadow_and_centred():
    for cols, rows in ((80, 24), (120, 30), (160, 45)):
        sc = cs.Scene(cols, rows, woven=True)
        colours = {c for (_, fg, bg) in sc.pic_cells.values() for c in (fg, bg)}
        assert cs.HILITE in colours and cs.DARK in colours
        xs = [x for x, _ in sc.pic_cells]
        assert abs(min(xs) - (cols - 1 - max(xs))) <= 1
    # too narrow for both words: the picture says Optic and the window caption keeps the rest
    wide, narrow = cs.Scene(120, 30), cs.Scene(64, 22)
    assert len(narrow.pic_cells) < len(wide.pic_cells) and "Optic Setup" in _text(narrow.render(20.0, INFO))


def test_half_blocks_hide_terminal_hairlines():
    red, blue, gold = (150, 28, 34), (34, 40, 82), (214, 162, 74)
    # the hairline is the background colour: put it where it matches the neighbour
    assert cs._half(red, blue, blue, gold) == "▀"     # blue above: ▀ draws a blue hairline on top
    assert cs._half(red, blue, gold, red) == "▄"      # red below: ▄ draws a red hairline under


def test_256_colour_frames_and_diffs():
    sc = cs.Scene(80, 24, truecolor=False, woven=True)
    grid = sc.render(5.0, INFO, "busy")
    colours = {c for row in grid for _, fg, bg, _ in row for c in (fg, bg) if c is not None}
    assert colours and all(isinstance(c, int) and 16 <= c <= 255 for c in colours)
    assert cs.diff(grid, grid, sc.ink) == ""
    full = cs.diff(cs.blank_grid(80, 24), grid, sc.ink)
    assert "\x1b[22;38;5;" in full and "\x1b[2;1H" in full and "38;2;" not in full


def test_setup_messages_become_short_steps():
    label, total, is_model = cs._step_for("Downloading and calibrating x/y (about 3 GB for the default model, one time) …", False)
    assert (label, total, is_model) == ("First-impressions model", 3e9, True)
    assert cs._step_for("Downloading and calibrating a/b (about 3 GB for the default model, one time) …", True)[1] is None
    assert cs._step_for("Installing PyTorch and Transformers (about 1 GB, one time) …", False)[0] == "PyTorch and Transformers"
    assert cs._step_for("Creating a private Python environment at /x …", False)[0] == "Python environment"


def test_download_probe_counts_blobs(tmp_path):
    blobs = tmp_path / "models--a--b" / "blobs"
    blobs.mkdir(parents=True)
    (blobs / "one").write_bytes(b"x" * 10)
    (blobs / "two.incomplete").write_bytes(b"x" * 5)
    assert cs._hub_probe(tmp_path, "a/b")() == (15, True)
    assert cs._hub_probe(tmp_path, "local-only") is None


def test_no_terminal_means_the_old_plain_lines():
    calls = []

    class Steer:
        DEFAULT_STEERING_MODEL = "a/b"

        @staticmethod
        def setup_local_model(model_id=None, **kw):
            calls.append((model_id, kw))
            return {"ok": True}

    out = io.StringIO()
    with redirect_stdout(out):
        assert cs.run_setup(Steer(), None) is True
        assert cs.with_scene("Reading your footprint", lambda: 42) == 42
    assert out.getvalue() == "Local model ready.\n"
    assert calls == [(None, {})]
