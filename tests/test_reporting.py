from datetime import date
from pathlib import Path

from docx import Document
from pypdf import PdfReader

from torque_test.domain.protocol import Direction, Measurement
from torque_test.domain.session import PointResult, TestMetadata as Metadata, TestSession as TorqueSession
from torque_test.services.reporting import (
    _compact_torque_range,
    build_certificate_replacements,
    build_raw_record_replacements,
    export_a5_certificate_pdf,
    replace_docx_placeholders,
)


def test_docx_placeholder_replacement_across_split_runs(tmp_path) -> None:
    template = tmp_path / "template.docx"
    output = tmp_path / "output.docx"
    document = Document()
    paragraph = document.add_paragraph("编号：")
    paragraph.add_run("$Factory").bold = True
    paragraph.add_run("Number$").bold = True
    paragraph.add_run("；完成")
    document.save(template)

    replace_docx_placeholders(template, output, {"$FactoryNumber$": "TQ-001"})

    result = Document(output).paragraphs[0]
    assert result.text == "编号：TQ-001；完成"
    assert result.runs[1].bold is True


def _measurement(value: float, direction: Direction) -> Measurement:
    return Measurement(value, value, "N·m", direction, False, True, "D", 2, b"TEST")


def test_sparse_points_keep_clockwise_and_counterclockwise_template_rows_separate() -> None:
    clockwise = PointResult(Direction.CLOCKWISE, 20)
    counterclockwise = PointResult(Direction.COUNTERCLOCKWISE, 80)
    for value in (19.9, 20, 20.1):
        clockwise.add(_measurement(value, Direction.CLOCKWISE))
    session = TorqueSession([clockwise, counterclockwise])

    raw = build_raw_record_replacements(Metadata(), session, "TL-TEST")
    certificate = build_certificate_replacements(Metadata(), session, "TL-TEST")

    assert raw["$Data10$"] == "20"
    assert raw["$Data20$"] == ""
    assert raw["$Data40$"] == "80"
    assert raw["$Data44$"] == ""  # 逆时针未采满3次，不输出平均值。
    assert certificate["$PositiveCheckPointOne$"] == "20"
    assert certificate["$PositiveCheckPointTwo$"] == ""


def test_a5_certificate_pdf_contains_ui_fields_and_clockwise_readings(tmp_path) -> None:
    point = PointResult(Direction.CLOCKWISE, 20)
    for value in (19.9, 20, 20.1):
        point.add(_measurement(value, Direction.CLOCKWISE))
    reverse = PointResult(Direction.COUNTERCLOCKWISE, 80)
    for value in (79.8, 80, 80.2):
        reverse.add(_measurement(value, Direction.COUNTERCLOCKWISE))
    metadata = Metadata(
        model="TW-100",
        specifications="预置式扭力扳手",
        factory_number="SN-001",
        range_max=100,
        range_text="0～100 N·m",
        resolution_text="0.01 N·m",
        accuracy_level=1,
        standard_name="扭矩标准机",
        standard_number="STD-01",
        tester="检验员甲",
        test_date=date(2026, 7, 28),
    )
    output = tmp_path / "certificate.pdf"
    template = Path(__file__).parents[1] / "templates" / "证书模板_A5.pdf"

    export_a5_certificate_pdf(output, template, metadata, TorqueSession([point, reverse]), "TL-001")

    reader = PdfReader(output)
    assert len(reader.pages) == 1
    page = reader.pages[0]
    assert round(float(page.mediabox.width), 3) == 595.276
    assert round(float(page.mediabox.height), 3) == 419.528
    text = page.extract_text()
    for expected in ("TW-100", "SN-001", "预置式扭力扳手", "0～100N·m", "19.9", "20.1", "0.5", "测试员：", "检验员甲", "2026年07月28日"):
        assert expected in text
    assert "79.8" not in text  # 参考证书只预留顺时针扭矩值。
    result_fonts: list[str] = []

    def collect_result_fonts(text, _cm, transform, font, _size) -> None:
        if 100 < transform[5] < 125 and text.strip() and font:
            result_fonts.append(str(font.get("/BaseFont", "")))

    page.extract_text(visitor_text=collect_result_fonts)
    assert any("Helvetica" in font for font in result_fonts)
    assert any("Heiti" in font or "STSong" in font for font in result_fonts)


def test_certificate_range_unit_is_compact() -> None:
    assert _compact_torque_range("50NM") == "50N·m"
    assert _compact_torque_range("50 N·m") == "50N·m"
    assert _compact_torque_range("50N·m") == "50N·m"
    assert _compact_torque_range("0～100 Nm") == "0～100N·m"
