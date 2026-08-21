"""LN2000串口与V1协议独立诊断工具。"""

from __future__ import annotations

import argparse
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
import time

import serial
from serial.tools import list_ports

from torque_test.domain.protocol import ProtocolError, V1StreamParser, parse_v1_frame


@dataclass
class DiagnosticLog:
    """同时保存并显示诊断过程中的每一行文字。"""

    lines: list[str] = field(default_factory=list)

    def write(self, message: str) -> None:
        self.lines.append(message)
        print(message)

    def save(self, directory: Path = Path("logs")) -> Path:
        directory.mkdir(parents=True, exist_ok=True)
        output = directory / f"serial_diagnostic_{datetime.now():%Y%m%d_%H%M%S}.txt"
        output.write_text("\n".join(self.lines) + "\n", encoding="utf-8")
        return output


def explain_invalid_v1(data: bytes) -> list[str]:
    """分析原始字节中疑似V1帧无效的原因。"""
    reasons: list[str] = []
    candidates = [data[index:index + 9] for index in range(max(1, len(data) - 8)) if data[index:index + 1] == b"\x02"]
    if not candidates:
        return ["未找到V1起始字节02"]
    for frame in candidates:
        if len(frame) != 9:
            reasons.append(f"疑似帧长度不足9字节：{len(frame)}字节")
            continue
        try:
            parse_v1_frame(frame)
        except ProtocolError as exc:
            reasons.append(str(exc))
    return reasons or ["收到的数据未形成完整有效V1帧"]


def _contains_possible_v2(data: bytes) -> bool:
    """判断数据中是否出现55 55开头、AA AA结尾的15字节V2特征。"""
    return any(data[index:index + 2] == b"\x55\x55" and data[index + 13:index + 15] == b"\xAA\xAA" for index in range(max(0, len(data) - 14)))


def run_diagnostic(port: str, baudrate: int, duration: float, invert_direction: bool, log: DiagnosticLog) -> int:
    """打开串口、接收原始字节并判断连接与协议；返回诊断退出码。"""
    log.write(f"串口：{port}，参数：{baudrate} 8N1，监听：{duration:g}秒")
    try:
        connection = serial.Serial(
            port=port,
            baudrate=baudrate,
            bytesize=serial.EIGHTBITS,
            parity=serial.PARITY_NONE,
            stopbits=serial.STOPBITS_ONE,
            timeout=0.05,
        )
    except Exception as exc:
        log.write(f"最终结论：串口连接失败：{exc}")
        return 2
    log.write("串口打开成功，请在仪表上按【打印】键。")
    try:
        connection.reset_input_buffer()
        deadline = time.monotonic() + max(0, duration)
        received = bytearray()
        parser = V1StreamParser(invert_direction=invert_direction)
        measurements = []
        while time.monotonic() < deadline:
            chunk = connection.read(max(1, connection.in_waiting))
            if chunk:
                received.extend(chunk)
                measurements.extend(parser.feed(chunk))
            else:
                time.sleep(min(0.01, max(0, deadline - time.monotonic())))
        if not received:
            log.write("没有收到任何字节；串口虽然能打开，但请检查端口、接线和仪表打印设置。")
            log.write("最终结论：连接状态未确认，协议尚无法判断。")
            return 3
        log.write(f"收到{len(received)}字节：{bytes(received).hex(' ').upper()}")
        if measurements:
            for index, measurement in enumerate(measurements, start=1):
                log.write(
                    f"第{index}帧：{measurement.value_nm:g} N·m，{measurement.direction.label}，"
                    f"{'峰值' if measurement.peak_mode else '跟踪'}，{measurement.range_code}档"
                )
            log.write(f"最终结论：串口连接成功，V1协议有效，共解析{len(measurements)}帧。")
            return 0
        log.write("V1协议无效：" + "；".join(explain_invalid_v1(bytes(received))))
        if _contains_possible_v2(bytes(received)):
            log.write("检测到55 55 ... AA AA的15字节特征，疑似V2帧。")
        log.write("最终结论：串口收到数据，但当前V1协议无效。")
        return 4
    finally:
        connection.close()


def _choose_port() -> str:
    ports = [item.device for item in list_ports.comports()]
    if ports:
        print("发现串口：" + "、".join(ports))
    return input("请输入串口名称（例如COM3）：").strip()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--port", help="串口名称，例如COM3")
    parser.add_argument("--baudrate", type=int, default=9600)
    parser.add_argument("--duration", type=float, default=15)
    parser.add_argument("--invert-direction", action="store_true")
    args = parser.parse_args()
    port = args.port or _choose_port()
    if not port:
        print("没有输入串口名称。")
        return 1
    log = DiagnosticLog()
    result = run_diagnostic(port, args.baudrate, args.duration, args.invert_direction, log)
    output = log.save()
    print(f"诊断日志：{output.resolve()}")
    return result


if __name__ == "__main__":
    raise SystemExit(main())
