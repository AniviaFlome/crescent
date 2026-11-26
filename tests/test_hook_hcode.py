import pytest

from crescent.hook.hcode import parse_hook_code, validate_hook_code


def test_parse_standard_textractor_hcodes():
    p1 = parse_hook_code("/HS4@401000")
    assert p1.kind == "H"
    assert p1.encoding == "shift_jis"
    assert p1.is_string is True
    assert p1.data_offset == 4
    assert p1.address == 0x401000

    p2 = parse_hook_code("HQN-4*8:C@12345:game.exe")
    assert p2.encoding == "utf-16le"
    assert p2.no_context is True
    assert p2.data_offset == -4
    assert p2.data_indirect == 8
    assert p2.split_offset == 0xC
    assert p2.address == 0x12345
    assert p2.module == "game.exe"

    p3 = parse_hook_code("HW-8*4:8@0:gdi32.dll:TextOutW")
    assert p3.encoding == "utf-16le"
    assert p3.is_string is False
    assert p3.data_offset == -8
    assert p3.data_indirect == 4
    assert p3.split_offset == 8
    assert p3.address == 0
    assert p3.module == "gdi32.dll"
    assert p3.function == "TextOutW"

    p4 = parse_hook_code("HS65001#4@0:msvcrt:strlen")
    assert p4.codepage == 65001
    assert p4.encoding == "utf-8"

    p5 = parse_hook_code("HVC65001-4@0x1000:libfoo.so")
    assert p5.encoding == "utf-8"
    assert p5.data_offset == -4
    assert p5.address == 0x1000


def test_parse_native_symbol_relative_and_r_e_codes():
    nat = parse_hook_code("HV@libpango-1.0.so!pango_layout_set_text")
    assert nat.native_symbol is True
    assert nat.module == "libpango-1.0.so"
    assert nat.function == "pango_layout_set_text"
    assert nat.encoding == "utf-8"

    rel = parse_hook_code("HQ@+0x12340:GameAssembly.so")
    assert rel.relative is True
    assert rel.address == 0x12340
    assert rel.module == "GameAssembly.so"

    rc = parse_hook_code("R@0x7fff1234")
    assert rc.kind == "R"
    assert rc.address == 0x7FFF1234

    ec = parse_hook_code("E:unity-il2cpp")
    assert ec.kind == "E"
    assert ec.function == "unity-il2cpp"


@pytest.mark.parametrize("bad", ["", "   ", "X@401000", "HS4", "HS4@", "HS4@not_hex", "H@lib.so!"])
def test_invalid_hook_codes_fail(bad):
    ok, err = validate_hook_code(bad)
    assert ok is False
    assert err
    with pytest.raises(ValueError):
        parse_hook_code(bad)
