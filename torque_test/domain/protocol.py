from __future__ import annotations

from dataclasses import dataclass
from enum import Enum


class Direction(str, Enum):
    """仪表测量方向枚举；数据库中保存英文值，界面显示中文标签。"""

    CLOCKWISE = "clockwise"
    COUNTERCLOCKWISE = "counterclockwise"

    @property
    def label(self) -> str:
        """返回界面使用的中文方向名称。"""
        return "顺时针" if self is Direction.CLOCKWISE else "逆时针"


# 状态字A的D4～D2单位编码与单位名称的对应关系。
UNIT_NAMES = {
    0b001: "lbf·in",
    0b010: "kgf·cm",
    0b100: "N·m",
    0b011: "kgf·m",
    0b101: "lbf·ft",
}

# 各原始单位换算为N·m的倍率；原始值乘以倍率得到统一测量值。
TO_NM = {
    "lbf·in": 0.1129848290276167,
    "kgf·cm": 0.0980665,
    "N·m": 1.0,
    "kgf·m": 9.80665,
    "lbf·ft": 1.3558179483314004,
}


@dataclass(frozen=True)
class Measurement:
    """一帧串口报文解析后的测量对象。

    value为仪表原始数值，value_nm为换算后的N·m数值，unit为原始单位；
    direction为方向，overload为超载标志，peak_mode为峰值/跟踪状态，
    range_code为A/B/C/D量程档，decimals为小数位数，raw为完整原始字节。
    """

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
        """把原始字节转换成便于查看和保存的十六进制字符串。"""
        return self.raw.hex(" ").upper()


class ProtocolError(ValueError):
    """串口报文不符合LN2000 V1协议时抛出的异常。"""

    pass


def parse_v1_frame(frame: bytes, *, invert_direction: bool = False) -> Measurement:
    """解析一帧固定9字节的LN2000 V1报文。

    参数：
        frame: 完整9字节报文，格式为STX+状态A+状态B+5位ASCII数字+CR。
        invert_direction: 是否把协议方向反转，用于适配传感器反向安装。

    返回：
        包含原始值、N·m值、方向、单位和状态的Measurement对象。

    异常：
        ProtocolError: 长度、起止符、固定状态位、数字或单位编码无效。
    """
    if len(frame) != 9:
        raise ProtocolError(f"V1数据帧长度应为9字节，实际为{len(frame)}字节")
    if frame[0] != 0x02 or frame[-1] != 0x0D:
        raise ProtocolError("V1数据帧起止符错误")
    status_a, status_b = frame[1], frame[2]
    if not status_a & 0x80:
        raise ProtocolError("状态字A固定高位无效")
    if not status_b & 0x40:
        raise ProtocolError("状态字B固定高位无效")
    # 协议文档写的是5位ASCII数字，但实机在数值较短时使用0x20空格左补齐，
    # 例如"  004"；同时兼容文档描述的"00004"零补齐形式。
    number_field = frame[3:8].decode("ascii", errors="replace")
    digits = number_field.lstrip(" ")
    if not digits or not digits.isdigit():
        raise ProtocolError("测量值不是有效的5字符ASCII数字（允许左侧空格补齐）")

    decimals = status_a & 0b11
    raw_number = int(digits)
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
    """V1字节流解析器，可处理噪声、半包、粘包和一次收到多帧。"""

    FRAME_SIZE = 9

    def __init__(self, *, invert_direction: bool = False) -> None:
        """创建解析器；invert_direction表示是否反转报文中的方向位。"""
        self.buffer = bytearray()
        self.invert_direction = invert_direction
        self.rejected_frames = 0

    def feed(self, data: bytes) -> list[Measurement]:
        """把新收到的字节加入缓冲区并解析所有完整数据帧。

        参数：data为本次串口读取到的任意长度字节。
        返回：本次能够成功提取出的Measurement列表，可能为空或包含多项。
        """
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
