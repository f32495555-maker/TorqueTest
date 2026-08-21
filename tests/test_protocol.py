import math

import pytest

from torque_test.domain.protocol import Direction, ProtocolError, V1StreamParser, parse_v1_frame


def frame(value_digits: str, *, decimals: int = 2, ccw: bool = False, unit: int = 0b100, overload: bool = False) -> bytes:
    status_a = 0x80 | (0x40 if ccw else 0) | (0x20 if overload else 0) | (unit << 2) | decimals
    status_b = 0x80 | 0x40
    return bytes([0x02, status_a, status_b]) + value_digits.encode("ascii") + bytes([0x0D])


def test_parse_v1_nm_clockwise() -> None:
    result = parse_v1_frame(frame("01234"))
    assert result.value == 12.34
    assert result.value_nm == 12.34
    assert result.direction is Direction.CLOCKWISE
    assert result.peak_mode is True
    assert result.unit == "N·m"


def test_parse_v1_converts_lbf_ft_and_direction() -> None:
    result = parse_v1_frame(frame("00100", decimals=1, ccw=True, unit=0b101))
    assert result.direction is Direction.COUNTERCLOCKWISE
    assert result.value == 10.0
    assert math.isclose(result.value_nm, 13.558179483314004)


def test_stream_parser_handles_noise_partial_and_sticky_frames() -> None:
    parser = V1StreamParser()
    first = frame("01000")
    second = frame("02000", ccw=True)
    assert parser.feed(b"noise" + first[:4]) == []
    results = parser.feed(first[4:] + second)
    assert [item.value for item in results] == [10.0, 20.0]
    assert results[1].direction is Direction.COUNTERCLOCKWISE


def test_invalid_digits_are_rejected() -> None:
    invalid = bytearray(frame("01000"))
    invalid[5] = ord("X")
    with pytest.raises(ProtocolError):
        parse_v1_frame(bytes(invalid))


def test_parse_real_device_frame_with_space_padded_number() -> None:
    # 2026-08-20从LN2000实机抓取：逆时针、N·m、2位小数、Track、C档，数值"  004"。
    result = parse_v1_frame(bytes.fromhex("02 D2 60 20 20 30 30 34 0D"))
    assert result.value == 0.04
    assert result.value_nm == 0.04
    assert result.direction is Direction.COUNTERCLOCKWISE
    assert result.unit == "N·m"
    assert result.peak_mode is False
    assert result.range_code == "C"


def test_space_padding_is_only_valid_on_the_left() -> None:
    invalid = bytes.fromhex("02 D2 60 30 20 30 30 34 0D")
    with pytest.raises(ProtocolError):
        parse_v1_frame(invalid)
