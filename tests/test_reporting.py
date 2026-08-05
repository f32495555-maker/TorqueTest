from docx import Document

from torque_test.services.reporting import replace_docx_placeholders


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

