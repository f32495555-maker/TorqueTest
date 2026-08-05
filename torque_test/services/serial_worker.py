from __future__ import annotations

import threading
import time
from typing import Callable

import serial
from serial.tools import list_ports

from ..domain.protocol import Measurement, V1StreamParser


def available_ports() -> list[str]:
    """枚举当前操作系统检测到的串口设备名称。"""
    return [port.device for port in list_ports.comports()]


class SerialReader:
    """独立于界面线程的串口后台读取器，避免串口等待导致窗口卡顿。"""

    def __init__(
        self,
        port: str,
        baudrate: int,
        *,
        invert_direction: bool = False,
        on_measurement: Callable[[Measurement], None],
        on_error: Callable[[str], None],
        on_state: Callable[[bool], None],
    ) -> None:
        """初始化串口读取器。

        port为COM口或设备路径，baudrate为波特率，invert_direction控制方向反转；
        on_measurement在解析出测量值时调用，on_error报告异常，on_state报告连接状态。
        """
        self.port = port
        self.baudrate = baudrate
        self.parser = V1StreamParser(invert_direction=invert_direction)
        self.on_measurement = on_measurement
        self.on_error = on_error
        self.on_state = on_state
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None

    def start(self) -> None:
        """启动守护线程；已经运行时不重复创建线程。"""
        if self._thread and self._thread.is_alive():
            return
        self._stop.clear()
        self._thread = threading.Thread(target=self._run, name="serial-reader", daemon=True)
        self._thread.start()

    def stop(self) -> None:
        """通知线程停止并最多等待2秒，防止关闭程序时串口线程残留。"""
        self._stop.set()
        if self._thread and self._thread.is_alive():
            self._thread.join(timeout=2)

    def _run(self) -> None:
        """线程主体：以8N1打开串口，循环读取字节并交给V1流式解析器。"""
        try:
            with serial.Serial(
                port=self.port,
                baudrate=self.baudrate,
                bytesize=serial.EIGHTBITS,
                parity=serial.PARITY_NONE,
                stopbits=serial.STOPBITS_ONE,
                timeout=0.2,
            ) as connection:
                self.on_state(True)
                while not self._stop.is_set():
                    data = connection.read(connection.in_waiting or 1)
                    for measurement in self.parser.feed(data):
                        self.on_measurement(measurement)
                    if not data:
                        time.sleep(0.01)
        except Exception as exc:  # hardware errors must reach the operator
            self.on_error(str(exc))
        finally:
            self.on_state(False)
