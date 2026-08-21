import serial_diagnostic


def _v1_frame() -> bytes:
    # 顺时针、未超载、N·m、2位小数、峰值、D档、数值12.34。
    return bytes.fromhex("02 92 C0 30 31 32 33 34 0D")


class _FakeSerial:
    """供测试使用的内存串口，只在第一次read时返回指定数据。"""

    payload = b""

    def __init__(self, **kwargs) -> None:
        self.remaining = self.payload
        self.closed = False

    @property
    def in_waiting(self) -> int:
        return len(self.remaining)

    def reset_input_buffer(self) -> None:
        return None

    def read(self, size: int) -> bytes:
        result = self.remaining[:size]
        self.remaining = self.remaining[size:]
        return result

    def close(self) -> None:
        self.closed = True


def _run_with_payload(monkeypatch, payload: bytes) -> tuple[int, str]:
    _FakeSerial.payload = payload
    monkeypatch.setattr(serial_diagnostic.serial, "Serial", _FakeSerial)
    log = serial_diagnostic.DiagnosticLog()
    result = serial_diagnostic.run_diagnostic("COM_TEST", 9600, 0.002, False, log)
    return result, "\n".join(log.lines)


def test_diagnostic_reports_valid_v1(monkeypatch) -> None:
    code, text = _run_with_payload(monkeypatch, _v1_frame())
    assert code == 0
    assert "V1协议有效" in text
    assert "12.34 N·m" in text


def test_diagnostic_reports_open_but_no_bytes(monkeypatch) -> None:
    code, text = _run_with_payload(monkeypatch, b"")
    assert code == 3
    assert "没有收到任何字节" in text
    assert "协议尚无法判断" in text


def test_diagnostic_reports_invalid_v1_and_possible_v2(monkeypatch) -> None:
    possible_v2 = bytes.fromhex("55 55 00 00 00 00 00 00 00 00 00 00 00 AA AA")
    code, text = _run_with_payload(monkeypatch, possible_v2)
    assert code == 4
    assert "V1协议无效" in text
    assert "疑似V2帧" in text


def test_invalid_v1_explains_bad_end_marker() -> None:
    invalid = bytearray(_v1_frame())
    invalid[-1] = 0x0A
    reasons = serial_diagnostic.explain_invalid_v1(bytes(invalid))
    assert any("起止符错误" in reason for reason in reasons)
