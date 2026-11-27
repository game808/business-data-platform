"""Generate the styled small-top-up monthly summary without third-party packages."""

from __future__ import annotations

import io
import zipfile
from collections import defaultdict
from html import escape


MONTH_NAMES = ("一月", "二月", "三月", "四月", "五月", "六月",
               "七月", "八月", "九月", "十月", "十一月", "十二月")


def _inline_cell(reference: str, value: object, style: int) -> str:
    text = escape(str(value), quote=False)
    return f'<c r="{reference}" s="{style}" t="inlineStr"><is><t>{text}</t></is></c>'


def _number_cell(reference: str, value: object, style: int) -> str:
    number = float(value or 0)
    return f'<c r="{reference}" s="{style}"><v>{number:.10f}</v></c>'


def build_micro_topup_monthly_xlsx(dashboard: dict) -> bytes:
    """Return a formatted XLSX grouped vertically by month, channel and monthly total."""
    if dashboard.get("businessType") not in {"micro_topup", "qinghai_topup"}:
        raise ValueError("该 Excel 模板仅用于小额话费或青海话费")
    qinghai = dashboard.get("businessType") == "qinghai_topup"
    detail_metric = "count" if qinghai else "profit"
    year = str(dashboard.get("displayYear") or dashboard.get("distributorYear") or "")
    grouped: dict[str, list[dict]] = defaultdict(list)
    for row in dashboard.get("distributorMonthlyRows") or []:
        period = str(row.get("period") or "")
        if not period.startswith(year + "-"):
            continue
        amount = float(row.get("amount") or 0)
        count = float(row.get("count") or 0)
        profit = row.get("profit")
        if amount == 0 and count == 0 and profit in (None, 0, 0.0):
            continue
        grouped[period].append(row)

    xml_rows = [
        '<row r="1" ht="28" customHeight="1">'
        + _inline_cell("A1", "月份", 1)
        + _inline_cell("B1", "渠道", 1)
        + _inline_cell("C1", "充值金额", 1)
        + _inline_cell("D1", "充值笔数" if qinghai else "利润", 1)
        + "</row>"
    ]
    merges: list[str] = []
    row_number = 2
    for month in range(1, 13):
        period = f"{year}-{month:02d}"
        month_rows = grouped.get(period, [])
        if not month_rows:
            continue
        start = row_number
        total_amount = 0.0
        total_profit = 0.0
        for item in month_rows:
            amount = float(item.get("amount") or 0)
            profit = float(item.get(detail_metric) or 0)
            total_amount += amount
            total_profit += profit
            xml_rows.append(
                f'<row r="{row_number}" ht="23" customHeight="1">'
                + _inline_cell(f"A{row_number}", MONTH_NAMES[month - 1] if row_number == start else "", 2)
                + _inline_cell(f"B{row_number}", item.get("distributor") or "未分类", 3)
                + _number_cell(f"C{row_number}", amount, 4)
                + _number_cell(f"D{row_number}", profit, 4)
                + "</row>"
            )
            row_number += 1
        if row_number - start > 1:
            merges.append(f"A{start}:A{row_number - 1}")
        xml_rows.append(
            f'<row r="{row_number}" ht="25" customHeight="1">'
            + _inline_cell(f"A{row_number}", "", 5)
            + _inline_cell(f"B{row_number}", "合计", 5)
            + _number_cell(f"C{row_number}", total_amount, 6)
            + _number_cell(f"D{row_number}", total_profit, 6)
            + "</row>"
        )
        row_number += 1

    merge_xml = ""
    if merges:
        merge_xml = f'<mergeCells count="{len(merges)}">' + "".join(
            f'<mergeCell ref="{reference}"/>' for reference in merges
        ) + "</mergeCells>"
    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheetViews><sheetView workbookViewId="0" showGridLines="0">'
        '<pane ySplit="1" topLeftCell="A2" activePane="bottomLeft" state="frozen"/>'
        '</sheetView></sheetViews>'
        '<sheetFormatPr defaultRowHeight="20"/>'
        '<cols><col min="1" max="1" width="12" customWidth="1"/>'
        '<col min="2" max="2" width="24" customWidth="1"/>'
        '<col min="3" max="4" width="18" customWidth="1"/></cols>'
        f'<sheetData>{"".join(xml_rows)}</sheetData>{merge_xml}'
        '<pageMargins left="0.35" right="0.35" top="0.5" bottom="0.5" header="0.2" footer="0.2"/>'
        '<pageSetup orientation="portrait" fitToWidth="1" fitToHeight="0"/>'
        '</worksheet>'
    )
    styles_xml = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <numFmts count="1"><numFmt numFmtId="164" formatCode="#,##0.00"/></numFmts>
  <fonts count="3">
    <font><sz val="11"/><name val="Arial"/><family val="2"/></font>
    <font><b/><color rgb="FFFFFFFF"/><sz val="14"/><name val="Microsoft YaHei"/></font>
    <font><b/><color rgb="FFFFFFFF"/><sz val="12"/><name val="Microsoft YaHei"/></font>
  </fonts>
  <fills count="5">
    <fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill>
    <fill><patternFill patternType="solid"><fgColor rgb="FF3F9DD3"/><bgColor indexed="64"/></patternFill></fill>
    <fill><patternFill patternType="solid"><fgColor rgb="FFFFFBF5"/><bgColor indexed="64"/></patternFill></fill>
    <fill><patternFill patternType="solid"><fgColor rgb="FFF5F9FC"/><bgColor indexed="64"/></patternFill></fill>
  </fills>
  <borders count="2"><border/><border><left style="thin"><color rgb="FFB7D7EB"/></left><right style="thin"><color rgb="FFB7D7EB"/></right><top style="thin"><color rgb="FFB7D7EB"/></top><bottom style="thin"><color rgb="FFB7D7EB"/></bottom></border></borders>
  <cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
  <cellXfs count="7">
    <xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>
    <xf numFmtId="0" fontId="1" fillId="2" borderId="1" xfId="0" applyAlignment="1"><alignment horizontal="center" vertical="center"/></xf>
    <xf numFmtId="0" fontId="0" fillId="4" borderId="1" xfId="0" applyAlignment="1"><alignment horizontal="center" vertical="center"/></xf>
    <xf numFmtId="0" fontId="0" fillId="3" borderId="1" xfId="0" applyAlignment="1"><alignment horizontal="center" vertical="center"/></xf>
    <xf numFmtId="164" fontId="0" fillId="3" borderId="1" xfId="0" applyNumberFormat="1" applyAlignment="1"><alignment horizontal="right" vertical="center"/></xf>
    <xf numFmtId="0" fontId="2" fillId="2" borderId="1" xfId="0" applyAlignment="1"><alignment horizontal="center" vertical="center"/></xf>
    <xf numFmtId="164" fontId="2" fillId="2" borderId="1" xfId="0" applyNumberFormat="1" applyAlignment="1"><alignment horizontal="right" vertical="center"/></xf>
  </cellXfs>
  <cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>
</styleSheet>'''
    content_types = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>
</Types>'''
    package_rels = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>
</Relationships>'''
    workbook_xml = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="{escape(year)}月度摘要" sheetId="1" r:id="rId1"/></sheets></workbook>'''
    workbook_rels = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>
<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
</Relationships>'''
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", package_rels)
        archive.writestr("xl/workbook.xml", workbook_xml)
        archive.writestr("xl/_rels/workbook.xml.rels", workbook_rels)
        archive.writestr("xl/worksheets/sheet1.xml", sheet_xml)
        archive.writestr("xl/styles.xml", styles_xml)
    return output.getvalue()


def _column_name(index: int) -> str:
    result = ""
    while index:
        index, remainder = divmod(index - 1, 26)
        result = chr(65 + remainder) + result
    return result


def _package_workbook(sheet_xml: str, styles_xml: str, sheet_name: str) -> bytes:
    content_types = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Types xmlns="http://schemas.openxmlformats.org/package/2006/content-types">
<Default Extension="rels" ContentType="application/vnd.openxmlformats-package.relationships+xml"/>
<Default Extension="xml" ContentType="application/xml"/>
<Override PartName="/xl/workbook.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet.main+xml"/>
<Override PartName="/xl/worksheets/sheet1.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.worksheet+xml"/>
<Override PartName="/xl/styles.xml" ContentType="application/vnd.openxmlformats-officedocument.spreadsheetml.styles+xml"/>
</Types>'''
    package_rels = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/officeDocument" Target="xl/workbook.xml"/>
</Relationships>'''
    workbook_xml = f'''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="{escape(sheet_name)}" sheetId="1" r:id="rId1"/></sheets></workbook>'''
    workbook_rels = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships">
<Relationship Id="rId1" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/worksheet" Target="worksheets/sheet1.xml"/>
<Relationship Id="rId2" Type="http://schemas.openxmlformats.org/officeDocument/2006/relationships/styles" Target="styles.xml"/>
</Relationships>'''
    output = io.BytesIO()
    with zipfile.ZipFile(output, "w", zipfile.ZIP_DEFLATED) as archive:
        archive.writestr("[Content_Types].xml", content_types)
        archive.writestr("_rels/.rels", package_rels)
        archive.writestr("xl/workbook.xml", workbook_xml)
        archive.writestr("xl/_rels/workbook.xml.rels", workbook_rels)
        archive.writestr("xl/worksheets/sheet1.xml", sheet_xml)
        archive.writestr("xl/styles.xml", styles_xml)
    return output.getvalue()


def build_manager_monthly_xlsx(dashboard: dict) -> bytes:
    """Return a horizontal monthly manager workbook matching the business template."""
    if dashboard.get("businessType") != "manager_topup":
        raise ValueError("该 Excel 模板仅用于客户经理话费")
    year = str(dashboard.get("displayYear") or dashboard.get("entityYear") or "")
    source_rows = [
        row for row in (dashboard.get("entityMonthlyRows") or [])
        if str(row.get("period") or "").startswith(year + "-")
    ]
    nonzero_months = [
        int(str(row["period"])[5:7]) for row in source_rows
        if float(row.get("primary") or 0) != 0 or float(row.get("count") or 0) != 0
    ]
    start_month = min(nonzero_months) if nonzero_months else 1
    months = [int(dashboard["exportMonth"][5:7])] if dashboard.get("exportMonth") else list(range(start_month, 13))
    lookup = {
        (str(row.get("period")), str(row.get("city") or ""), str(row.get("manager") or "")): row
        for row in source_rows
    }
    managers: list[tuple[str, str]] = []
    for row in source_rows:
        key = (str(row.get("city") or ""), str(row.get("manager") or ""))
        if key in managers:
            continue
        if any(
            float(lookup.get((f"{year}-{month:02d}", *key), {}).get("primary") or 0) != 0
            or float(lookup.get((f"{year}-{month:02d}", *key), {}).get("count") or 0) != 0
            for month in months
        ):
            managers.append(key)

    top_cells = [_inline_cell("A1", "地市", 1), _inline_cell("B1", "客户经理", 1)]
    second_cells = [_inline_cell("A2", "", 1), _inline_cell("B2", "", 1)]
    merges = ["A1:A2", "B1:B2"]
    for offset, month in enumerate(months):
        amount_col = 3 + offset * 2
        count_col = amount_col + 1
        amount_name, count_name = _column_name(amount_col), _column_name(count_col)
        top_cells.append(_inline_cell(f"{amount_name}1", f"{year}-{month:02d}", 1))
        top_cells.append(_inline_cell(f"{count_name}1", "", 1))
        second_cells.append(_inline_cell(f"{amount_name}2", "充值金额(元)", 2))
        second_cells.append(_inline_cell(f"{count_name}2", "充值笔数", 2))
        merges.append(f"{amount_name}1:{count_name}1")
    xml_rows = [
        '<row r="1" ht="25" customHeight="1">' + "".join(top_cells) + "</row>",
        '<row r="2" ht="27" customHeight="1">' + "".join(second_cells) + "</row>",
    ]
    for row_number, (city, manager) in enumerate(managers, start=3):
        cells = [_inline_cell(f"A{row_number}", city or "未填写", 3),
                 _inline_cell(f"B{row_number}", manager or "未填写", 3)]
        for offset, month in enumerate(months):
            values = lookup.get((f"{year}-{month:02d}", city, manager), {})
            amount_col = _column_name(3 + offset * 2)
            count_col = _column_name(4 + offset * 2)
            cells.append(_number_cell(f"{amount_col}{row_number}", values.get("primary") or 0, 4))
            cells.append(_number_cell(f"{count_col}{row_number}", values.get("count") or 0, 5))
        xml_rows.append(f'<row r="{row_number}" ht="22" customHeight="1">' + "".join(cells) + "</row>")
    last_column = _column_name(2 + len(months) * 2)
    merge_xml = f'<mergeCells count="{len(merges)}">' + "".join(
        f'<mergeCell ref="{reference}"/>' for reference in merges
    ) + "</mergeCells>"
    sheet_xml = (
        '<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
        '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
        '<sheetViews><sheetView workbookViewId="0" showGridLines="0">'
        '<pane xSplit="2" ySplit="2" topLeftCell="C3" activePane="bottomRight" state="frozen"/>'
        '</sheetView></sheetViews><sheetFormatPr defaultRowHeight="20"/>'
        f'<cols><col min="1" max="1" width="11" customWidth="1"/><col min="2" max="2" width="15" customWidth="1"/><col min="3" max="{2 + len(months) * 2}" width="15" customWidth="1"/></cols>'
        f'<sheetData>{"".join(xml_rows)}</sheetData>{merge_xml}'
        f'<autoFilter ref="A2:{last_column}{max(2, len(managers) + 2)}"/>'
        '<pageMargins left="0.25" right="0.25" top="0.4" bottom="0.4" header="0.2" footer="0.2"/>'
        '<pageSetup orientation="landscape" fitToWidth="1" fitToHeight="0"/>'
        '</worksheet>'
    )
    styles_xml = '''<?xml version="1.0" encoding="UTF-8" standalone="yes"?>
<styleSheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">
  <numFmts count="2"><numFmt numFmtId="164" formatCode="#,##0.00"/><numFmt numFmtId="165" formatCode="0"/></numFmts>
  <fonts count="2"><font><sz val="10"/><name val="Microsoft YaHei"/></font><font><b/><sz val="10"/><name val="Microsoft YaHei"/></font></fonts>
  <fills count="4"><fill><patternFill patternType="none"/></fill><fill><patternFill patternType="gray125"/></fill><fill><patternFill patternType="solid"><fgColor rgb="FFB7D8EA"/><bgColor indexed="64"/></patternFill></fill><fill><patternFill patternType="solid"><fgColor rgb="FFF8FBFD"/><bgColor indexed="64"/></patternFill></fill></fills>
  <borders count="2"><border/><border><left style="thin"><color rgb="FF38434A"/></left><right style="thin"><color rgb="FF38434A"/></right><top style="thin"><color rgb="FF38434A"/></top><bottom style="thin"><color rgb="FF38434A"/></bottom></border></borders>
  <cellStyleXfs count="1"><xf numFmtId="0" fontId="0" fillId="0" borderId="0"/></cellStyleXfs>
  <cellXfs count="6">
    <xf numFmtId="0" fontId="0" fillId="0" borderId="0" xfId="0"/>
    <xf numFmtId="0" fontId="1" fillId="2" borderId="1" xfId="0" applyAlignment="1"><alignment horizontal="center" vertical="center" wrapText="1"/></xf>
    <xf numFmtId="0" fontId="1" fillId="2" borderId="1" xfId="0" applyAlignment="1"><alignment horizontal="center" vertical="center" wrapText="1"/></xf>
    <xf numFmtId="0" fontId="0" fillId="3" borderId="1" xfId="0" applyAlignment="1"><alignment horizontal="center" vertical="center"/></xf>
    <xf numFmtId="164" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyAlignment="1"><alignment horizontal="right" vertical="center"/></xf>
    <xf numFmtId="165" fontId="0" fillId="0" borderId="1" xfId="0" applyNumberFormat="1" applyAlignment="1"><alignment horizontal="center" vertical="center"/></xf>
  </cellXfs><cellStyles count="1"><cellStyle name="Normal" xfId="0" builtinId="0"/></cellStyles>
</styleSheet>'''
    return _package_workbook(sheet_xml, styles_xml, f"{year}客户经理月度摘要")
