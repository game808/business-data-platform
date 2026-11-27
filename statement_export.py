"""Render the approved simple statement from unchanged settlement amounts."""
import copy
import io
import re
import zipfile
from datetime import datetime, timedelta
from decimal import Decimal, InvalidOperation
from xml.etree import ElementTree as ET

NS = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
ET.register_namespace('', NS)


def q(name):
    return '{'+NS+'}'+name


def format_period(item):
    start, end = item['start'], item['end']
    try:
        a, b = datetime.fromisoformat(start), datetime.fromisoformat(end)
        boundary = b + timedelta(seconds=1) if len(end)>10 and b.second==59 else b
        midnight = not (a.hour or a.minute or a.second or boundary.hour or boundary.minute or boundary.second)
        if (len(start)>10 or len(end)>10) and not midnight:
            def time_text(value):
                return value.strftime('%H:%M:%S' if value.second else '%H:%M')
            return f'{a.month}.{a.day} {time_text(a)}\n至 {b.month}.{b.day} {time_text(b)}'
        return f'{a.month}.{a.day}-{b.month}.{b.day}'
    except ValueError:
        return start+' 至 '+end


def statement_filename(month, channel):
    year, month_number = month.split("-")
    channel = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", channel).strip().rstrip(". ")
    return f"{year}.{int(month_number)}月权益对账单（{channel}）.xlsx"


def prepare_statement(data):
    if not data['details']:
        raise ValueError('无可生成的结算明细')
    rows = [dict(row, periodLabel=format_period(row)) for row in data['details']]
    rows.sort(key=lambda row: Decimal(row['total']) < 0)
    if sum((Decimal(r['total']) for r in rows), Decimal(0)) != Decimal(data['total']):
        raise ValueError('账单明细与合计不一致，请重新核对核算数据')
    return {**data, 'details': rows, 'quantityTotal': sum(r['quantity'] or 0 for r in rows)}


def build_statement_xlsx(data):
    from app_paths import resource_path
    data = prepare_statement(data)
    with zipfile.ZipFile(resource_path('statement-template.xlsx')) as source:
        root = ET.fromstring(source.read('xl/worksheets/sheet1.xml'))
        sheet = root.find(q('sheetData'))
        original = {int(row.get('r')): copy.deepcopy(row) for row in sheet}
        sheet.clear()

        def row_at(source_row, target):
            row = copy.deepcopy(original[source_row])
            row.set('r', str(target))
            for cell in row:
                cell.set('r', re.sub(r'\d+$', str(target), cell.get('r', '')))
            return row

        def set_cell(row, col, value, formula=None):
            ref = col + row.get('r')
            cell = next((c for c in row if c.get('r') == ref), None)
            if cell is None:
                cell = ET.SubElement(row, q('c'), {'r': ref})
            for child in list(cell):
                cell.remove(child)
            cell.attrib.pop('t', None)
            if formula:
                ET.SubElement(cell, q('f')).text = formula
                ET.SubElement(cell, q('v')).text = str(value)
            elif isinstance(value, (int, Decimal)):
                ET.SubElement(cell, q('v')).text = str(value)
            else:
                cell.set('t', 'inlineStr')
                text = ET.SubElement(ET.SubElement(cell, q('is')), q('t'))
                text.set('{http://www.w3.org/XML/1998/namespace}space', 'preserve')
                text.text = str(value)

        row = row_at(2, 1); set_cell(row, 'A', data['issuer']+'对账单'); sheet.append(row)
        row = row_at(5, 2); set_cell(row, 'A', '致：'+data['company']); sheet.append(row)
        row = row_at(6, 3); set_cell(row, 'A', f"结算期间：{data['month']}-01 至 {data['end']}"); set_cell(row, 'D', '单位：人民币元'); sheet.append(row)
        sheet.append(row_at(7, 4))
        sheet.append(row_at(8, 5))
        for index, item in enumerate(data['details'], 6):
            row = row_at(9, index)
            values = [item['periodLabel'], item['product'], item['quantity'] if item['quantity'] is not None else '—',
                      Decimal(item['price']) if item['price'] is not None else '—', Decimal(item['total'])]
            for col, value in zip('ABCDE', values):
                set_cell(row, col, value, f'ROUND(C{index}*D{index},2)' if col=='E' and item['price'] is not None else None)
            row.set('ht', '32' if '\n' in item['periodLabel'] or len(item['product'])>25 else '24')
            row.set('customHeight', '1')
            sheet.append(row)
        total_row = 6 + len(data['details'])
        row = row_at(16, total_row)
        set_cell(row, 'C', data['quantityTotal'], f'SUM(C6:C{total_row-1})')
        set_cell(row, 'E', Decimal(data['total']), f'SUM(E6:E{total_row-1})')
        sheet.append(row)
        for source_row, offset in [(18, 2), (20, 4), (21, 5), (22, 6)]:
            sheet.append(row_at(source_row, total_row+offset))
        last_row = total_row+6
        dimension = root.find(q('dimension'))
        if dimension is None:
            dimension = ET.Element(q('dimension'))
            props = root.find(q('sheetPr'))
            root.insert(1 if props is not None else 0, dimension)
        dimension.set('ref', f'A1:E{last_row}')
        view = root.find(q('sheetViews')).find(q('sheetView'))
        view.set('zoomScale', '100'); view.set('zoomScaleNormal', '100')
        merges = root.find(q('mergeCells')); merges.clear()
        refs = ['A1:E1', 'A2:E2', 'A3:C3', 'D3:E3', f'A{total_row}:B{total_row}', f'A{total_row+2}:E{total_row+2}']
        for offset in (4, 5, 6):
            refs += [f'A{total_row+offset}:B{total_row+offset}', f'C{total_row+offset}:E{total_row+offset}']
        for ref in refs:
            ET.SubElement(merges, q('mergeCell'), {'ref': ref})
        merges.set('count', str(len(refs)))
        result = io.BytesIO()
        with zipfile.ZipFile(result, 'w', zipfile.ZIP_DEFLATED) as output:
            for entry in source.infolist():
                content = source.read(entry.filename)
                if entry.filename == 'xl/worksheets/sheet1.xml':
                    content = ET.tostring(root, encoding='utf-8', xml_declaration=True)
                elif entry.filename == 'xl/workbook.xml':
                    workbook = ET.fromstring(content)
                    for name in workbook.findall('.//'+q('definedName')):
                        if name.get('name') == '_xlnm.Print_Area':
                            title = workbook.find(q('sheets'))[0].get('name').replace("'", "''")
                            name.text = f"'{title}'!$A$1:$E${last_row}"
                    content = ET.tostring(workbook, encoding='utf-8', xml_declaration=True)
                output.writestr(entry, content)
        return result.getvalue()


def upstream_statement_filename(month):
    year, month_number = month.split("-")
    return f"{year}.{int(month_number)}月上游应收对账单.xlsx"


def build_upstream_statement_xlsx(data):
    """上游应收对账单 Excel：逐产品列净应收、扣款、已回款与未回款。"""
    from html import escape
    details = data.get('details', [])
    if not details:
        raise ValueError('无可生成的上游结算明细')
    headers = ['产品名称', '计费人数', '结算单价（元）', '结算收入（元）', '退费扣款（元）',
               '产品扣罚（元）', '净应收（元）', '已回款（元）', '未回款（元）']
    col_count = len(headers)

    def money_cell(value):
        if value is None or value == '':
            return None
        try:
            return Decimal(str(value))
        except (InvalidOperation, ValueError):
            return str(value)

    def to_number(value):
        try:
            return Decimal(str(value))
        except (InvalidOperation, ValueError):
            return value

    xml_rows = []
    # 标题行
    title = f"{data.get('issuer', '')}上游应收对账单"
    xml_rows.append('<row r="1" ht="30" customHeight="1">' +
                    _inline_cell('A1', title, 1) + '</row>')
    # 结算期间
    period = f"结算期间：{data.get('month', '')}-01 至 {data.get('end', '')}"
    xml_rows.append('<row r="2" ht="22" customHeight="1">' +
                    _inline_cell('A2', period, 2) + '</row>')
    # 表头
    header_cells = ''.join(_inline_cell(f'{_col_letter(i)}{3}', headers[i], 1)
                           for i in range(col_count))
    xml_rows.append(f'<row r="3" ht="24" customHeight="1">{header_cells}</row>')
    # 明细
    row_number = 4
    numeric_cols = {2, 3, 4, 5, 6, 7, 8}  # 金额及人数列为数字
    for d in details:
        values = [d.get('product'), d.get('quantity') if d.get('quantity') is not None else '—',
                  money_cell(d.get('price')), money_cell(d.get('income')),
                  money_cell(d.get('refundDeduction')), money_cell(d.get('penaltyDeduction')),
                  money_cell(d.get('net')), money_cell(d.get('received')),
                  money_cell(d.get('outstanding'))]
        cells = ''.join(
            _number_cell(f'{_col_letter(i)}{row_number}', v, 4)
            if i in numeric_cols and v is not None and not isinstance(v, str)
            else _inline_cell(f'{_col_letter(i)}{row_number}', v if v is not None else '—', 3)
            for i, v in enumerate(values))
        xml_rows.append(f'<row r="{row_number}" ht="23" customHeight="1">{cells}</row>')
        row_number += 1
    # 合计行
    total_values = ['合计', None, None, None, None, None,
                    to_number(data.get('totalNet')), to_number(data.get('totalReceived')),
                    to_number(data.get('totalOutstanding'))]
    total_cells = ''.join(
        _number_cell(f'{_col_letter(i)}{row_number}', v, 6)
        if i >= 6 and v is not None and not isinstance(v, str)
        else _inline_cell(f'{_col_letter(i)}{row_number}', v if v is not None else '—', 5)
        for i, v in enumerate(total_values))
    xml_rows.append(f'<row r="{row_number}" ht="24" customHeight="1">{total_cells}</row>')

    merges = [f'A1:{_col_letter(col_count - 1)}1', f'A2:{_col_letter(col_count - 1)}2']
    merge_xml = (f'<mergeCells count="{len(merges)}">' +
                 ''.join(f'<mergeCell ref="{r}"/>' for r in merges) + '</mergeCells>')
    col_widths = ''.join(
        f'<col min="{i + 1}" max="{i + 1}" width="{18 if i == 0 else 13}" customWidth="1"/>'
        for i in range(col_count))
    sheet_xml = ('<?xml version="1.0" encoding="UTF-8" standalone="yes"?>'
                 '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main">'
                 '<sheetViews><sheetView workbookViewId="0" showGridLines="0">'
                 '<pane ySplit="3" topLeftCell="A4" activePane="bottomLeft" state="frozen"/>'
                 '</sheetView></sheetViews>'
                 '<sheetFormatPr defaultRowHeight="20"/>'
                 f'<cols>{col_widths}</cols>'
                 f'<sheetData>{"".join(xml_rows)}</sheetData>{merge_xml}'
                 '<pageMargins left="0.35" right="0.35" top="0.5" bottom="0.5" header="0.2" footer="0.2"/>'
                 '<pageSetup orientation="landscape" fitToWidth="1" fitToHeight="0"/>'
                 '</worksheet>')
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
    from xlsx_export import _package_workbook
    return _package_workbook(sheet_xml, styles_xml, '上游应收对账单')


def _col_letter(index):
    from xlsx_export import _column_name
    return _column_name(index + 1)


def _inline_cell(reference, value, style):
    from xlsx_export import _inline_cell as _ic
    return _ic(reference, value, style)


def _number_cell(reference, value, style):
    from xlsx_export import _number_cell as _nc
    return _nc(reference, value, style)
