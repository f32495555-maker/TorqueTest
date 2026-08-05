from __future__ import annotations

from copy import copy
from datetime import datetime
from pathlib import Path
import shutil

from docx import Document
from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from ..domain.protocol import Direction
from ..domain.session import TestMetadata, TestSession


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
    headers = ["序号", "系统编号", "单位", "出厂编号", "方向", "测试点(N·m)", "第1次", "第2次", "第3次", "平均值", "相对误差(%)", "重复性(%)", "判定", "测试日期"]
    sheet.append(headers)
    for index, point in enumerate(session.points, start=1):
        readings = point.readings + [None] * (3 - len(point.readings))
        complete = point.complete
        sheet.append([
            index, system_number, metadata.company, metadata.factory_number, point.direction.label,
            point.nominal, *readings[:3], point.average if complete else None,
            point.relative_error(session.error_formula) if complete else None,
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
    for column, width in {"A": 7, "B": 24, "C": 18, "D": 16, "E": 10, "F": 14, "G": 12, "H": 12, "I": 12, "J": 12, "K": 15, "L": 13, "M": 10, "N": 13}.items():
        sheet.column_dimensions[column].width = width
    for row in range(2, sheet.max_row + 1):
        for column in range(6, 13):
            sheet.cell(row, column).number_format = "0.000"
        sheet.cell(row, 14).number_format = "yyyy-mm-dd"
    sheet.freeze_panes = "A2"
    workbook.save(output)
    return output


def build_certificate_replacements(metadata: TestMetadata, session: TestSession, system_number: str) -> dict[str, str]:
    """把业务数据转换成“证书模板占位符→显示文本”的字典。"""
    points = [p for p in session.points if p.direction is Direction.CLOCKWISE]
    result = {
        "$SysNumber$": system_number,
        "$CompanyName$": metadata.company,
        "$Manufacturer$": metadata.manufacturer,
        "$AccuracyLevel$": str(metadata.accuracy_level),
        "$DisplayResolution$": str(metadata.resolution),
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
        "$Resolution$": _number(metadata.resolution),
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
        "$CheckPointToValue$": f"{_number(metadata.range_max)} N·m",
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
