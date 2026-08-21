from __future__ import annotations

from copy import copy
from datetime import datetime
from io import BytesIO
import os
from pathlib import Path
import re
import shutil
import sys

from docx import Document
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
from pypdf import PdfReader, PdfWriter
from reportlab.lib.colors import white
from reportlab.lib.pagesizes import A5, landscape
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.cidfonts import UnicodeCIDFont
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen import canvas

from ..domain.protocol import Direction
from ..domain.session import TestMetadata, TestSession


A5_LANDSCAPE = landscape(A5)
CERTIFICATE_FONT = "TorqueCertificateChinese"


def replace_docx_placeholders(template: Path, output: Path, replacements: dict[str, str]) -> Path:
    """从Word模板副本生成报告并替换占位符。

    template为只读模板，output为新报告路径，replacements为“占位符→文本”字典；
    返回生成文件路径，原模板不会被修改。
    """
    output.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(template, output)
    document = Document(output)
    for paragraph in _all_paragraphs(document):
        _replace_across_runs(paragraph, replacements)
    document.save(output)
    return output


def export_record_workbook(output: Path, metadata: TestMetadata, session: TestSession, system_number: str) -> Path:
    """导出Excel测试记录。

    output为xlsx输出路径，metadata为基本资料，session为测试结果，system_number为系统编号；
    每个测试点输出一行，并设置表头、边框、数字格式、列宽和冻结行。
    """
    output.parent.mkdir(parents=True, exist_ok=True)
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = "测试记录"
    headers = ["序号", "系统编号", "单位", "出厂编号", "方向", "测试点(N·m)", "第1次", "第2次", "第3次", "平均值", "相对误差(%)", "最大误差(%)", "重复性(%)", "判定", "测试日期"]
    sheet.append(headers)
    for index, point in enumerate(session.points, start=1):
        readings = point.readings + [None] * (3 - len(point.readings))
        complete = point.complete
        sheet.append([
            index, system_number, metadata.company, metadata.factory_number, point.direction.label,
            point.nominal, *readings[:3], point.average if complete else None,
            point.relative_error(session.error_formula) if complete else None,
            point.maximum_error if complete else None,
            point.repeatability if complete else None,
            point.status(metadata.accuracy_level, session.error_formula).value, metadata.test_date,
        ])
    header_fill = PatternFill("solid", fgColor="1F4E78")
    thin = Side(style="thin", color="A6A6A6")
    for cell in sheet[1]:
        cell.fill = header_fill
        cell.font = Font(color="FFFFFF", bold=True)
        cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for row in sheet.iter_rows():
        for cell in row:
            cell.border = Border(left=thin, right=thin, top=thin, bottom=thin)
            cell.alignment = copy(cell.alignment)
            cell.alignment = Alignment(horizontal="center", vertical="center", wrap_text=True)
    for column, width in {"A": 7, "B": 24, "C": 18, "D": 16, "E": 10, "F": 14, "G": 12, "H": 12, "I": 12, "J": 12, "K": 15, "L": 15, "M": 13, "N": 10, "O": 13}.items():
        sheet.column_dimensions[column].width = width
    for row in range(2, sheet.max_row + 1):
        for column in range(6, 14):
            sheet.cell(row, column).number_format = "0.000"
        sheet.cell(row, 15).number_format = "yyyy-mm-dd"
    sheet.freeze_panes = "A2"
    workbook.save(output)
    return output


def export_a5_certificate_pdf(
    output: Path,
    template: Path,
    metadata: TestMetadata,
    session: TestSession,
    system_number: str,
) -> Path:
    """按参考版式生成单页A5横向检测证书PDF。

    output为导出文件，template为从设计PDF提取的A5矢量底版；metadata提供界面输入值，
    session提供顺时针测试点和仪表读数。system_number保留在PDF元数据中便于追溯。
    """
    if not template.exists():
        raise FileNotFoundError(f"未找到A5证书模板：{template}")
    _register_certificate_font()
    overlay_stream = BytesIO()
    layer = canvas.Canvas(overlay_stream, pagesize=A5_LANDSCAPE, pageCompression=1)
    layer.setTitle(f"检测证书_{metadata.factory_number or system_number}")
    layer.setAuthor(metadata.tester or "TorqueTest")
    _draw_certificate_values(layer, metadata, session)
    layer.showPage()
    layer.save()
    overlay_stream.seek(0)

    background_reader = PdfReader(template)
    if len(background_reader.pages) != 1:
        raise ValueError("A5证书模板必须只有1页")
    writer = PdfWriter(clone_from=template)
    page = writer.pages[0]
    page.merge_page(PdfReader(overlay_stream).pages[0])
    output.parent.mkdir(parents=True, exist_ok=True)
    writer.add_metadata({
        "/Title": f"检测证书_{metadata.factory_number or system_number}",
        "/Subject": f"系统编号：{system_number}",
        "/Author": metadata.tester or "TorqueTest",
    })
    with output.open("wb") as stream:
        writer.write(stream)
    return output


def _draw_certificate_values(layer: canvas.Canvas, metadata: TestMetadata, session: TestSession) -> None:
    """在A5证书底版的固定坐标绘制界面数据和顺时针仪表读数。"""
    layer.setFillColorRGB(0.12, 0.12, 0.12)
    details = [
        (metadata.model, 94, 292.5, 200),
        (metadata.specifications or metadata.instrument_name, 94, 266.5, 200),
        (metadata.factory_number, 405, 292.5, 155),
        (_standard_device_text(metadata), 405, 266.5, 155),
        (f"{_number(metadata.accuracy_level)}%", 405, 240.5, 155),
    ]
    for value, x, y, width in details:
        _draw_fitted(layer, value, x, y, width, 9.5, minimum_size=6.5)
    _draw_compact_torque_range(
        layer,
        metadata.range_text or f"{_number(metadata.range_max)}N·m",
        94,
        240.5,
        200,
        9.5,
        minimum_size=6.5,
    )

    clockwise_points = [point for point in session.points if point.direction is Direction.CLOCKWISE][:3]
    column_centers = (72.3, 176.8, 281.3, 385.5, 490.4)
    row_baselines = (190.4, 163.5, 136.5)
    for row, point in enumerate(clockwise_points):
        readings = point.readings + [None, None, None]
        maximum_error = point.maximum_error if point.complete else None
        values = [point.nominal, readings[0], readings[1], readings[2], maximum_error]
        for center, value in zip(column_centers, values):
            _draw_centered(layer, _number(value), center, row_baselines[row], 9.3)

    # 参考底版中的测试结果是固定文字；覆盖后根据软件判定动态写入。
    layer.setFillColor(white)
    layer.rect(20, 103.0, 510, 18.5, stroke=0, fill=1)
    layer.rect(20, 50.0, 78, 21.0, stroke=0, fill=1)
    layer.setFillColorRGB(0.12, 0.12, 0.12)
    _draw_certificate_result(
        layer,
        _certificate_result_text(clockwise_points, metadata, session),
        22,
        108.0,
        500,
        9.3,
        minimum_size=7.5,
    )
    _draw_fitted(layer, "测试员：", 24, 55.5, 65, 10.8, minimum_size=9)
    _draw_fitted(layer, metadata.tester, 90, 55.5, 176, 9.5, minimum_size=7)
    _draw_fitted(layer, metadata.test_date.strftime("%Y年%m月%d日"), 357, 55.5, 180, 9.5, minimum_size=7)


def _standard_device_text(metadata: TestMetadata) -> str:
    """组合标准器名称和编号，避免任一字段被遗漏。"""
    if metadata.standard_name and metadata.standard_number:
        return f"{metadata.standard_name}（{metadata.standard_number}）"
    return metadata.standard_name or metadata.standard_number


def _compact_torque_range(value: str) -> str:
    """把量程末尾的扭矩单位规范为N·m，并去掉单位内部多余空格。"""
    return re.sub(r"(?i)\s*N\s*[·•⋅.]?\s*M\b", "N·m", value.strip())


def _draw_compact_torque_range(
    layer: canvas.Canvas,
    value: str,
    x: float,
    y: float,
    max_width: float,
    font_size: float,
    *,
    minimum_size: float,
) -> None:
    """绘制量程；保留N·m写法，并压缩中文字体给中点预留的过宽字距。"""
    value = _compact_torque_range(value)
    match = re.search(r"N·m$", value)
    if not match:
        _draw_fitted(layer, value, x, y, max_width, font_size, minimum_size=minimum_size)
        return

    prefix = value[:match.start()]
    unit = match.group()
    font = _active_certificate_font()
    size = font_size
    while size > minimum_size:
        compact_spacing = -0.37 * size
        width = (
            pdfmetrics.stringWidth(prefix, font, size)
            + pdfmetrics.stringWidth(unit, font, size)
            + compact_spacing * (len(unit) - 1)
        )
        if width <= max_width:
            break
        size -= 0.25

    text = layer.beginText(x, y)
    text.setFont(font, size)
    text.textOut(prefix)
    text.setCharSpace(-0.37 * size)
    text.textOut(unit)
    text.setCharSpace(0)
    layer.drawText(text)


def _certificate_result_text(points, metadata: TestMetadata, session: TestSession) -> str:
    """根据顺时针测试完成情况和判定生成证书结论。"""
    if not points or any(not point.complete for point in points):
        return "测试结果：测试数据尚未完成。"
    qualified = all(
        point.status(metadata.accuracy_level, session.error_formula).value == "合格"
        for point in points
    )
    conclusion = "符合" if qualified else "不符合"
    return f"测试结果：测量值{conclusion} ISO 6789、GB/T 15729 和 ASME B107.14M 标准要求。"


def _draw_certificate_result(
    layer: canvas.Canvas,
    value: str,
    x: float,
    y: float,
    max_width: float,
    font_size: float,
    *,
    minimum_size: float,
) -> None:
    """中英文分别选用合适字体绘制证书结论，使标准编号间距和基线保持一致。"""
    if not value:
        return
    chinese_font = _active_certificate_font()
    latin_font = "Helvetica"
    standards = re.compile(r"(ISO 6789|GB/T 15729|ASME B107\.14M)")
    runs = [
        (part, latin_font if standards.fullmatch(part) else chinese_font)
        for part in standards.split(value)
        if part
    ]
    size = font_size
    while size > minimum_size and sum(pdfmetrics.stringWidth(text, font, size) for text, font in runs) > max_width:
        size -= 0.25

    text_object = layer.beginText(x, y)
    for text, font in runs:
        text_object.setFont(font, size)
        text_object.textOut(text)
    layer.drawText(text_object)


def _register_certificate_font() -> None:
    """注册可嵌入的中文无衬线字体；Windows优先使用微软雅黑。"""
    if CERTIFICATE_FONT in pdfmetrics.getRegisteredFontNames():
        return
    candidates: list[tuple[Path, int]] = []
    if sys.platform == "win32":
        windows = Path(os.environ.get("WINDIR", "C:/Windows"))
        candidates.extend([(windows / "Fonts/simhei.ttf", 0), (windows / "Fonts/msyh.ttc", 0)])
    elif sys.platform == "darwin":
        candidates.extend([
            (Path("/System/Library/Fonts/STHeiti Medium.ttc"), 1),
            (Path("/System/Library/Fonts/STHeiti Light.ttc"), 1),
            (Path("/System/Library/Fonts/Supplemental/Arial Unicode.ttf"), 0),
        ])
    for font_path, subfont_index in candidates:
        if not font_path.exists():
            continue
        try:
            pdfmetrics.registerFont(TTFont(CERTIFICATE_FONT, str(font_path), subfontIndex=subfont_index))
            return
        except Exception:
            continue
    pdfmetrics.registerFont(UnicodeCIDFont("STSong-Light"))


def _active_certificate_font() -> str:
    """返回已注册字体名称；无系统字体时使用ReportLab中文CID字体。"""
    return CERTIFICATE_FONT if CERTIFICATE_FONT in pdfmetrics.getRegisteredFontNames() else "STSong-Light"


def _draw_fitted(
    layer: canvas.Canvas,
    value: str,
    x: float,
    y: float,
    max_width: float,
    font_size: float,
    *,
    minimum_size: float,
) -> None:
    """在限定宽度中左对齐绘制文本，过长时逐步缩小字号。"""
    if not value:
        return
    font = _active_certificate_font()
    size = font_size
    while size > minimum_size and pdfmetrics.stringWidth(value, font, size) > max_width:
        size -= 0.25
    if pdfmetrics.stringWidth(value, font, size) > max_width:
        original = value
        while value and pdfmetrics.stringWidth(value + "...", font, size) > max_width:
            value = value[:-1]
        value = value + "..." if value != original else value
    layer.setFont(font, size)
    layer.drawString(x, y, value)


def _draw_centered(layer: canvas.Canvas, value: str, center_x: float, y: float, font_size: float) -> None:
    """在表格单元格中心绘制数值。"""
    if not value:
        return
    layer.setFont(_active_certificate_font(), font_size)
    layer.drawCentredString(center_x, y, value)


def build_certificate_replacements(metadata: TestMetadata, session: TestSession, system_number: str) -> dict[str, str]:
    """把业务数据转换成“证书模板占位符→显示文本”的字典。"""
    points = [p for p in session.points if p.direction is Direction.CLOCKWISE]
    result = {
        "$SysNumber$": system_number,
        "$CompanyName$": metadata.company,
        "$Manufacturer$": metadata.manufacturer,
        "$AccuracyLevel$": str(metadata.accuracy_level),
        "$DisplayResolution$": metadata.resolution_text or str(metadata.resolution),
        "$EnvironmentTemperature$": metadata.temperature,
        "$RelativeHumidity$": metadata.humidity,
        "$StandardDeviceNumber$": metadata.standard_number,
        "$StandardDeviceCertificateNumber$": metadata.certificate_number,
        "$StandardDeviceSpecifications$": metadata.specifications,
        "$StandardDeviceCertificateValidity$": "",
        "$CertificateValidityPeriod$": "",
        "$TestDateFormat$": metadata.test_date.strftime("%Y年%m月%d日"),
        "$TestPlace$": metadata.test_place,
        "$Tester$": metadata.tester,
        "$ZeroError$": "0",
        "$base01$": metadata.instrument_name,
        "$base02$": metadata.factory_number,
    }
    names = ("One", "Two", "Three")
    # 模板固定预留3个顺时针位置；用户未填写的测试点必须替换为空，不能残留占位符。
    for name in names:
        prefix = f"$PositiveCheckPoint{name}"
        result[f"{prefix}$"] = ""
        result[f"{prefix}Average$"] = ""
        result[f"{prefix}Relative$"] = ""
        result[f"{prefix}Repeat$"] = ""
    for name, point in zip(names, points):
        prefix = f"$PositiveCheckPoint{name}"
        result[f"{prefix}$"] = _number(point.nominal)
        result[f"{prefix}Average$"] = _number(point.average if point.complete else None)
        result[f"{prefix}Relative$"] = _number(point.relative_error(session.error_formula) if point.complete else None)
        result[f"{prefix}Repeat$"] = _number(point.repeatability if point.complete else None)
    return result


def build_raw_record_replacements(metadata: TestMetadata, session: TestSession, system_number: str) -> dict[str, str]:
    """把双方向测试数据转换成“原始记录模板占位符→显示文本”的字典。"""
    display_resolution = metadata.resolution / metadata.range_max * 100 if metadata.range_max else 0
    result = {
        "$SysNumber$": system_number,
        "$CompanyName$": metadata.company,
        "$FactoryNumber$": metadata.factory_number,
        "$Specifications$": metadata.specifications,
        "$Manufacturer$": metadata.manufacturer,
        "$AccuracyLevel$": _number(metadata.accuracy_level),
        "$Resolution$": metadata.resolution_text or _number(metadata.resolution),
        "$DisplayResolution$": _number(display_resolution),
        "$EnvironmentTemperature$": metadata.temperature,
        "$RelativeHumidity$": metadata.humidity,
        "$StandardDeviceName$": metadata.standard_name,
        "$StandardDeviceNumber$": metadata.standard_number,
        "$StandardDeviceCertificateNumber$": metadata.certificate_number,
        "$StandardDeviceCertificateValidityFormat$": "",
        "$TestDateFormat$": metadata.test_date.strftime("%Y年%m月%d日"),
        "$TestPlace$": metadata.test_place,
        "$Tester$": metadata.tester,
        "$ZeroError$": "0",
        "$CheckPointNumber$": "3",
        "$CheckPointToValue$": metadata.range_text or f"{_number(metadata.range_max)} N·m",
        "$Wt1$": "", "$Wt2$": "", "$Wt3$": "", "$Wt4$": "",
    }
    # 原始记录模板固定有6行×7项，先全部置空，再按方向分别填入1～3行和4～6行。
    for row_number in range(1, 7):
        for column_number in range(7):
            result[f"$Data{row_number}{column_number}$"] = ""
    for direction, start_row in ((Direction.CLOCKWISE, 1), (Direction.COUNTERCLOCKWISE, 4)):
        points = [point for point in session.points if point.direction is direction]
        for offset, point in enumerate(points[:3]):
            row_number = start_row + offset
            readings = point.readings + [None, None, None]
            complete = point.complete
            values = [
                point.nominal, readings[0], readings[1], readings[2],
                point.average if complete else None,
                point.relative_error(session.error_formula) if complete else None,
                point.repeatability if complete else None,
            ]
            for column_number, value in enumerate(values):
                result[f"$Data{row_number}{column_number}$"] = _number(value)
    return result


def _all_paragraphs(document: Document):
    """遍历Word正文、表格、页眉和页脚中的全部段落。"""
    for paragraph in document.paragraphs:
        yield paragraph
    for table in document.tables:
        for row in table.rows:
            for cell in row.cells:
                yield from cell.paragraphs
    for section in document.sections:
        for part in (section.header, section.footer):
            yield from part.paragraphs
            for table in part.tables:
                for row in table.rows:
                    for cell in row.cells:
                        yield from cell.paragraphs


def _replace_across_runs(paragraph, replacements: dict[str, str]) -> None:
    """替换可能被Word拆分到多个run中的占位符，同时保留周围格式。"""
    for placeholder, value in replacements.items():
        while paragraph.runs:
            full_text = "".join(run.text for run in paragraph.runs)
            start = full_text.find(placeholder)
            if start < 0:
                break
            end = start + len(placeholder)
            cursor = 0
            start_run = start_offset = end_run = end_offset = None
            for index, run in enumerate(paragraph.runs):
                next_cursor = cursor + len(run.text)
                if start_run is None and cursor <= start < next_cursor:
                    start_run, start_offset = index, start - cursor
                if cursor < end <= next_cursor:
                    end_run, end_offset = index, end - cursor
                    break
                cursor = next_cursor
            if None in (start_run, start_offset, end_run, end_offset):
                break
            first = paragraph.runs[start_run]
            last = paragraph.runs[end_run]
            prefix = first.text[:start_offset]
            suffix = last.text[end_offset:]
            first.text = prefix + value + (suffix if start_run == end_run else "")
            if start_run != end_run:
                for index in range(start_run + 1, end_run):
                    paragraph.runs[index].text = ""
                last.text = suffix


def _number(value: float | None) -> str:
    """把数值格式化为最多3位小数，并去掉无意义的末尾0。"""
    return "" if value is None else f"{value:.3f}".rstrip("0").rstrip(".")


def safe_report_name(prefix: str, factory_number: str, suffix: str) -> str:
    """生成不含Windows非法文件名字符的报告名称。

    prefix为文件类型，factory_number为出厂编号，suffix为扩展名（如.docx）。
    """
    cleaned = "".join(char if char not in '\\/:*?\"<>|' else "_" for char in factory_number)
    return f"{prefix}_{cleaned or '未编号'}_{datetime.now():%Y%m%d_%H%M%S}{suffix}"
