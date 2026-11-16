from crescent.ui.selector import parse_slurp


def test_parse_slurp_basic():
    assert parse_slurp("100,200 640x360\n") == (100, 200, 640, 360)


def test_parse_slurp_negative_origin():
    assert parse_slurp("-10,-20 300x150") == (-10, -20, 300, 150)


def test_parse_slurp_rejects_garbage():
    assert parse_slurp("") is None
    assert parse_slurp("cancel") is None
    assert parse_slurp("12,34") is None


def test_parse_slurp_rejects_tiny():
    assert parse_slurp("0,0 5x5") is None


def test_parse_slurp_extra_whitespace():
    assert parse_slurp("  7,8   200x100  ") == (7, 8, 200, 100)
