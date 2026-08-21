"""从设计方提供的A4画板PDF中提取210×148毫米的A5横向证书底版。"""

from __future__ import annotations

import argparse
from pathlib import Path

from pypdf import PdfReader, PdfWriter, Transformation
from pypdf._page import PageObject


# 参考PDF中A5画板的左下角坐标（PDF点）。画板尺寸严格为210×148毫米。
A5_WIDTH = 210 / 25.4 * 72
A5_HEIGHT = 148 / 25.4 * 72
SOURCE_LEFT = 71.0
SOURCE_TOP = 52.874


def build_template(source: Path, output: Path) -> Path:
    """裁取参考PDF的A5有效区域，保留原有矢量、图片、颜色和线条。"""
    reader = PdfReader(source)
    if len(reader.pages) != 1:
        raise ValueError("参考证书PDF必须只有1页")
    source_page = reader.pages[0]
    source_bottom = float(source_page.mediabox.height) - SOURCE_TOP - A5_HEIGHT
    target = PageObject.create_blank_page(width=A5_WIDTH, height=A5_HEIGHT)
    target.merge_transformed_page(
        source_page,
        Transformation().translate(tx=-SOURCE_LEFT, ty=-source_bottom),
        over=True,
        expand=False,
    )
    output.parent.mkdir(parents=True, exist_ok=True)
    writer = PdfWriter()
    writer.add_page(target)
    writer.add_metadata({
        "/Title": "扭力扳手检测证书A5模板",
        "/Subject": "由检测证书中文参考PDF提取的210×148毫米矢量底版",
    })
    with output.open("wb") as stream:
        writer.write(stream)
    return output


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source", type=Path, help="设计方提供的参考PDF")
    parser.add_argument("output", type=Path, help="输出A5底版PDF")
    args = parser.parse_args()
    build_template(args.source, args.output)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
