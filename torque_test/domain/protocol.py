from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Direction(str, Enum):
    CLOCKWISE = "clockwise"
    COUNTERCLOCKWISE = "counterclockwise"

    @property
    def label(self) -> str:
        return "顺时针" if self is Direction.CLOCKWISE else "逆时针"


UNIT_NAMES = {
    0b001: "lbf·in",
    0b010: "kgf·cm",
    0b100: "N·m",
    0b011: "kgf·m",
    0b101: "lbf·ft",
}

TO_NM = {
    "lbf·in": 0.1129848290276167,
    "kgf·cm": 0.0980665,
    "N·m": 1.0,
    "kgf·m": 9.80665,
    "lbf·ft": 1.3558179483314004,
}


@dataclass(frozen=True)
class Measurement:
    value: float
    value_nm: float
    unit: str
    direction: Direction
    overload: bool
    peak_mode: bool
    range_code: str
    decimals: int
    raw: bytes

    @property
    def raw_hex(self) -> str:
        return self.raw.hex(" ").upper()


class ProtocolError(ValueError):
    pass


def parse_v1_frame(frame: bytes, *, invert_direction: bool = False) -> Measurement:
    if len(frame) != 9:
        raise ProtocolError(f"V1数据帧长度应为9字节，实际为{len(frame)}字节")
    if frame[0] != 0x02 or frame[-1] != 0x0D:
        raise ProtocolError("V1数据帧起止符错误")
    status_a, status_b = frame[1], frame[2]
    if not status_a & 0x80:
        raise ProtocolError("状态字A固定高位无效")
    if not status_b & 0x40:
        raise ProtocolError("状态字B固定高位无效")
    digits = frame[3:8]
    if not all(0x30 <= item <= 0x39 for item in digits):
        raise ProtocolError("测量值不是5位ASCII数字")

    decimals = status_a & 0b11
    raw_number = int(digits.decode("ascii"))
    value = raw_number / (10**decimals)
    unit_code = (status_a >> 2) & 0b111
    try:
        unit = UNIT_NAMES[unit_code]
    except KeyError as exc:
        raise ProtocolError(f"未知单位编码: {unit_code:03b}") from exc

    negative = bool(status_a & 0x40)
    if invert_direction:
        negative = not negative
    direction = Direction.COUNTERCLOCKWISE if negative else Direction.CLOCKWISE

    range_bits = ((status_b >> 5) & 1, (status_b >> 4) & 1, (status_b >> 1) & 1)
    range_code = {(1, 0, 0): "C", (0, 1, 0): "B", (0, 0, 1): "A", (0, 0, 0): "D"}.get(
        range_bits, "未知"
    )
    return Measurement(
        value=value,
        value_nm=value * TO_NM[unit],
        unit=unit,
        direction=direction,
        overload=bool(status_a & 0x20),
        peak_mode=bool(status_b & 0x80),
        range_code=range_code,
        decimals=decimals,
        raw=bytes(frame),
    )


class V1StreamParser:
    """Incremental parser that tolerates noise, partial reads and sticky frames."""

    FRAME_SIZE = 9

    def __init__(self, *, invert_direction: bool = False) -> None:
        self.buffer = bytearray()
        self.invert_direction = invert_direction
        self.rejected_frames = 0

    def feed(self, data: bytes) -> list[Measurement]:
        self.buffer.extend(data)
        result: list[Measurement] = []
        while True:
            try:
                start = self.buffer.index(0x02)
            except ValueError:
                self.buffer.clear()
                break
            if start:
                del self.buffer[:start]
            if len(self.buffer) < self.FRAME_SIZE:
                break
            candidate = bytes(self.buffer[: self.FRAME_SIZE])
            try:
                measurement = parse_v1_frame(candidate, invert_direction=self.invert_direction)
            except ProtocolError:
                del self.buffer[0]
                self.rejected_frames += 1
                continue
            del self.buffer[: self.FRAME_SIZE]
            result.append(measurement)
        return result

