from docx import Document

from torque_test.domain.protocol import Direction, Measurement
from torque_test.domain.session import PointResult, TestMetadata as Metadata, TestSession as TorqueSession
from torque_test.services.reporting import (
    build_certificate_replacements,
    build_raw_record_replacements,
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
