from __future__ import annotations

import csv
import io
import math
import re
import zipfile
from collections import defaultdict, deque
from decimal import Decimal, InvalidOperation
from datetime import date, datetime, timedelta
from functools import lru_cache
from pathlib import Path
from typing import Any, Iterable
from xml.etree import ElementTree as ET
from xml.parsers import expat
from business_rules import load_rules, matches_purchase_channel


MAX_ROWS = 500_000
MAX_COLUMNS = 256
MAX_CELLS = 5_000_000
MAX_XLSX_EXPANDED = 1024 * 1024 * 1024
MAX_XLSX_METADATA = 16 * 1024 * 1024
MAX_SHARED_STRINGS = 2_000_000
ROW_COUNT_METRIC = "__row_count__"


def _clean_header(value: Any, index: int) -> str:
    text = str(value).strip() if value is not None else ""
    return text or f"列{index + 1}"


def _unique_headers(values: Iterable[Any]) -> list[str]:
    used: dict[str, int] = {}
    result: list[str] = []
    for index, value in enumerate(values):
        base = _clean_header(value, index)
        used[base] = used.get(base, 0) + 1
        result.append(base if used[base] == 1 else f"{base}_{used[base]}")
    return result


def _rows_to_records(raw_rows: Iterable) -> list[dict[str, Any]]:
    iterator = iter(raw_rows)
    header = next((row for row in iterator if any(v not in (None, '') for v in row)), None)
    if header is None:
        raise ValueError("文件中没有数据")
    header = list(header)
    while header and header[-1] in (None, ''):
        header.pop()
    if len(header) > MAX_COLUMNS:
        raise ValueError("文件超过 256 列，请拆分后上传")
    headers = _unique_headers(header)
    records: list[dict[str, Any]] = []
    for raw in iterator:
        if not any(value not in (None, "") for value in raw):
            continue
        index = len(records) + 1
        if index > MAX_ROWS or index * len(headers) > MAX_CELLS:
            raise ValueError("文件超过 50 万行或 500 万单元格，未导入任何数据，请拆分后上传")
        if len(raw) > MAX_COLUMNS:
            raise ValueError("文件超过 256 列，请拆分后上传")
        padded = list(raw[: len(headers)]) + [None] * max(0, len(headers) - len(raw))
        records.append(dict(zip(headers, padded)))
    if not records:
        raise ValueError("文件只有表头，没有可分析的数据")
    return records


def read_csv_bytes(payload: bytes) -> list[dict[str, Any]]:
    text = None
    for encoding in ("utf-8-sig", "gb18030", "utf-8"):
        try:
            text = payload.decode(encoding)
            break
        except UnicodeDecodeError:
            continue
    if text is None:
        raise ValueError("无法识别 CSV 编码，请另存为 UTF-8 或 GB18030")
    text = text.replace("\x00", "").replace("\u2028", "\n").replace("\u2029", "\n")
    sample = text[:8192]
    try:
        dialect = csv.Sniffer().sniff(sample, delimiters=",\t;|")
    except csv.Error:
        dialect = csv.excel
    try:
        return _rows_to_records(csv.reader(io.StringIO(text, newline=""), dialect))
    except csv.Error:
        delimiter = "\t" if sample.count("\t") > sample.count(",") else ","
        return _rows_to_records(csv.reader(io.StringIO(text, newline=""), delimiter=delimiter, quotechar='"'))


def validate_xlsx(payload: bytes, fallback=False) -> None:
    with zipfile.ZipFile(io.BytesIO(payload)) as archive:
        entries = archive.infolist()
        if len(entries) > 2048 or sum(item.file_size for item in entries) > MAX_XLSX_EXPANDED:
            raise ValueError("Excel 解压后超过 1GB 安全上限，请清除多余格式或拆分文件")
        if len({item.filename for item in entries}) != len(entries):
            raise ValueError('Excel 包含重复内部文件，请另存为新的 XLSX')
        if any(item.flag_bits & 1 for item in entries):
            raise ValueError("不支持加密 Excel 文件")


def read_xlsx_bytes(payload: bytes) -> list[dict[str, Any]]:
    try:
        return _read_xlsx_without_dependencies(payload)
    except (zipfile.BadZipFile, ET.ParseError, expat.ExpatError, KeyError) as exc:
        raise ValueError('Excel 文件格式无效或文件已损坏，请重新另存为 XLSX') from exc


def _optional_sheet_records(raw_rows: Iterable) -> list[dict[str, Any]]:
    """空工作表不阻断其他工作表；存在数据的工作表仍沿用统一表头校验。"""
    try:
        return _rows_to_records(raw_rows)
    except ValueError as exc:
        if str(exc) in {"文件中没有数据", "文件只有表头，没有可分析的数据"}:
            return []
        raise


def _validate_combined_sheet_size(records: list[dict[str, Any]]) -> None:
    if len(records) > MAX_ROWS or sum(len(row) for row in records) > MAX_CELLS:
        raise ValueError("Excel 所有工作表合计超过 50 万行或 500 万单元格，请拆分后上传")


def _column_index(reference: str) -> int:
    letters = re.match(r"[A-Z]+", reference.upper())
    if not letters:
        return 0
    result = 0
    for char in letters.group(0):
        result = result * 26 + ord(char) - 64
    return result - 1


def _xlsx_date_styles(archive: zipfile.ZipFile) -> set[int]:
    if "xl/styles.xml" not in archive.namelist():
        return set()
    root = _xlsx_metadata(archive, "xl/styles.xml")
    namespace = {"x": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
    custom_formats = {
        int(node.attrib["numFmtId"]): node.attrib.get("formatCode", "")
        for node in root.findall("x:numFmts/x:numFmt", namespace)
    }
    built_in_dates = set(range(14, 23)) | set(range(45, 48))
    result: set[int] = set()
    for index, style in enumerate(root.findall("x:cellXfs/x:xf", namespace)):
        number_format_id = int(style.attrib.get("numFmtId", "0"))
        code = custom_formats.get(number_format_id, "").lower()
        code = re.sub(r'"[^"]*"|\[[^\]]*\]', "", code)
        if number_format_id in built_in_dates or ("y" in code and ("m" in code or "d" in code)):
            result.add(index)
    return result


def _xlsx_metadata(archive, path):
    if archive.getinfo(path).file_size > MAX_XLSX_METADATA:
        raise ValueError('Excel 样式或结构信息过多，请清除多余格式后另存为 XLSX')
    return ET.fromstring(archive.read(path))


def _xlsx_nodes(archive, path, tag):
    """Release completed nodes and their parent references while parsing."""
    with archive.open(path) as stream:
        stack = []
        for event, node in ET.iterparse(stream, events=('start', 'end')):
            if event == 'start':
                stack.append(node)
                continue
            if node.tag.rsplit('}', 1)[-1] == tag:
                yield node
                if len(stack) > 1:
                    stack[-2].remove(node)
                node.clear()
            stack.pop()


def _xlsx_sheet_rows(archive, path, shared_strings, date_styles, epoch):
    """Use SAX events so millions of formatting-only cells never allocate XML trees."""
    ns = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main}'
    row_tag, cell_tag, value_tag, text_tag = (ns+t for t in ('row','c','v','t'))
    ready = deque()
    cells, attrs = {}, None
    raw_parts, inline_parts, capture = [], [], None
    row_count = 0
    parser = expat.ParserCreate(namespace_separator='}')
    parser.buffer_text = True

    def start(tag, attributes):
        nonlocal cells, attrs, raw_parts, inline_parts, capture
        if tag == cell_tag:
            attrs, raw_parts, inline_parts = attributes, [], []
        elif tag == row_tag:
            cells = {}
        elif attrs is not None:
            if tag == value_tag:
                capture = raw_parts
            elif tag == text_tag and attrs.get('t') == 'inlineStr':
                capture = inline_parts

    def characters(value):
        if capture is not None:
            capture.append(value)

    def end(tag):
        nonlocal attrs, capture, row_count
        if tag == cell_tag:
            capture = None
            if not raw_parts and not inline_parts:
                attrs = None
                return
            kind = attrs.get('t', 'n')
            raw = ''.join(raw_parts) or None
            if kind == 'inlineStr':
                value = ''.join(inline_parts)
            elif kind == 's' and raw is not None:
                index = int(raw)
                if not 0 <= index < len(shared_strings):
                    raise ValueError('Excel 共享文字索引无效，请重新保存文件')
                value = shared_strings[index]
            elif kind == 'b':
                value = raw == '1' if raw is not None else None
            elif kind in {'str', 'e', 'd'}:
                value = raw
            elif raw in (None, ''):
                value = None
            else:
                try:
                    number = float(raw)
                    value = (epoch + timedelta(days=number) if int(attrs.get('s', '0')) in date_styles
                             else int(number) if number.is_integer() else number)
                except (ValueError, OverflowError) as exc:
                    raise ValueError('Excel 含有无效数值或日期') from exc
            if value not in (None, ''):
                column = _column_index(attrs.get('r', 'A1'))
                if column >= MAX_COLUMNS:
                    raise ValueError('文件有效数据超过 256 列，请拆分后上传')
                cells[column] = value
            attrs = None
        elif tag == row_tag:
            row_count += 1
            if row_count > MAX_ROWS * 10:
                raise ValueError('Excel 空白格式行过多，请清除多余格式后上传')
            if cells:
                ready.append([cells.get(i) for i in range(max(cells)+1)])
        elif tag in (value_tag, text_tag):
            capture = None

    def reject_dtd(*args):
        raise ValueError('不支持包含DTD声明的Excel文件')
    parser.StartElementHandler = start
    parser.EndElementHandler = end
    parser.CharacterDataHandler = characters
    parser.StartDoctypeDeclHandler = reject_dtd
    with archive.open(path) as stream:
        while True:
            chunk = stream.read(256*1024)
            parser.Parse(chunk, not chunk)
            while ready:
                yield ready.popleft()
            if not chunk:
                break


import business_rules
_RIGHTS_MONTH_SUFFIX = re.compile(r'\s*[（(]\d{6}[)）]\s*$')


def _rights_product_base(value):
    """去掉月份后缀与空白，得到用于口径判断的产品基名。"""
    text = _RIGHTS_MONTH_SUFFIX.sub('', str(value or '').strip())
    return re.sub(r'\s+', '', text)


def normalize_rights_product(value):
    """权益产品统计口径：带 (YYYYMM) 后缀的山西产品并回标准产品名。"""
    text = str(value or '').strip()
    base = _RIGHTS_MONTH_SUFFIX.sub('', text)
    return base if base in business_rules.rights_product_config()['canonical'] else text


def excluded_rights_product(value):
    """测试产品只保留原始记录，不进入看板和报表统计。"""
    return _rights_product_base(value) in business_rules.rights_product_config()['excluded']


def rights_statistics_records(records, product_field):
    """返回权益统计用的记录副本：排除测试产品，并把月份后缀并入标准产品名。

    原始记录不改写；调用方拿到的仍然是完整字段，可继续按原字段做维度统计。
    """
    prepared = []
    if not product_field:
        return [dict(row) for row in records]
    config = business_rules.rights_product_config()
    canonical, excluded, suffix = config['canonical'], config['excluded'], _RIGHTS_MONTH_SUFFIX
    for row in records:
        raw = row.get(product_field)
        base = suffix.sub('', str(raw or '').strip())
        if base in excluded:
            continue
        item = dict(row)
        original = str(raw or '').strip()
        if base in canonical:
            item[product_field] = base
        else:
            item[product_field] = original
        prepared.append(item)
    return prepared


def _rights_sheet_fields(rows, sheet_name):
    """Known rights sheets identify the product; retain original status and timestamp."""
    product = business_rules.rights_product_config()['sheetNames'].get(sheet_name.strip())
    if product:
        for row in rows:
            if '手机号' in row and '办理时间' in row and '分销商' in row:
                row.setdefault('产品名称', product)
    return rows


def _read_xlsx_without_dependencies(payload: bytes) -> list[dict[str, Any]]:
    """用 Python 标准库读取全部可见工作表，作为 openpyxl 不存在时的兜底。"""
    validate_xlsx(payload, fallback=True)
    try:
        archive = zipfile.ZipFile(io.BytesIO(payload))
    except zipfile.BadZipFile as exc:
        raise ValueError("Excel 文件格式无效或文件已损坏") from exc
    with archive:
        namespace = {"x": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}
        relationship_namespace = {"r": "http://schemas.openxmlformats.org/package/2006/relationships"}
        shared_strings: list[str] = []
        if "xl/sharedStrings.xml" in archive.namelist():
            shared_bytes = 0
            for item in _xlsx_nodes(archive, 'xl/sharedStrings.xml', 'si'):
                if len(shared_strings) >= MAX_SHARED_STRINGS:
                    raise ValueError('Excel 共享文字过多，请拆分文件')
                value = ''.join(node.text or '' for node in item.findall('.//x:t', namespace))
                shared_bytes += len(value.encode('utf-8'))
                if shared_bytes > 128 * 1024 * 1024:
                    raise ValueError('Excel 有效文字超过128MB，请拆分文件')
                shared_strings.append(value)

        workbook_root = _xlsx_metadata(archive, 'xl/workbook.xml')
        props = workbook_root.find('x:workbookPr', namespace)
        epoch = datetime(1904, 1, 1) if props is not None and props.get('date1904') in {'1', 'true'} else datetime(1899, 12, 30)
        sheets = [
            sheet for sheet in workbook_root.findall("x:sheets/x:sheet", namespace)
            if sheet.attrib.get("state", "visible") == "visible"
        ]
        if not sheets:
            raise ValueError("Excel 文件中没有可见工作表")
        relationships_root = _xlsx_metadata(archive, 'xl/_rels/workbook.xml.rels')
        relationship_targets = {}
        for relationship in relationships_root.findall("r:Relationship", relationship_namespace):
            if relationship.attrib.get("TargetMode") != "External":
                relationship_targets[relationship.attrib.get("Id")] = relationship.attrib.get("Target")
        date_styles = _xlsx_date_styles(archive)
        records: list[dict[str, Any]] = []
        include_sheet_name = len(sheets) > 1
        relationship_attribute = "{http://schemas.openxmlformats.org/officeDocument/2006/relationships}id"
        for sheet in sheets:
            target = relationship_targets.get(sheet.attrib.get(relationship_attribute))
            if not target:
                raise ValueError(f"无法定位工作表：{sheet.attrib.get('name', '未命名')}")
            sheet_path = target.lstrip("/")
            if not sheet_path.startswith("xl/"):
                sheet_path = "xl/" + sheet_path
            sheet_path = str(Path(sheet_path))
            if not sheet_path.startswith("xl/worksheets/") or sheet_path not in archive.namelist():
                raise ValueError("Excel 工作表路径无效")
            sheet_records = _optional_sheet_records(_xlsx_sheet_rows(archive, sheet_path, shared_strings, date_styles, epoch))
            _rights_sheet_fields(sheet_records, sheet.attrib.get('name', ''))
            for row in sheet_records:
                if include_sheet_name:
                    row["__工作表__"] = sheet.attrib.get("name", "未命名")
            records.extend(sheet_records)
            _validate_combined_sheet_size(records)
        if not records:
            raise ValueError("Excel 文件中没有可分析的数据")
        return records


def read_table(payload: bytes, filename: str) -> list[dict[str, Any]]:
    suffix = Path(filename).suffix.lower()
    if suffix in {".csv", ".tsv", ".txt"}:
        return read_csv_bytes(payload)
    if suffix == ".xlsx":
        return read_xlsx_bytes(payload)
    if suffix == ".xls":
        raise ValueError("暂不支持旧版 .xls，请在 Excel 中另存为 .xlsx")
    raise ValueError("仅支持 .csv、.tsv、.txt 和 .xlsx 文件")


def parse_date(value: Any) -> date | None:
    if value is None or value == "":
        return None
    if type(value) is str:
        text = value.strip()
        if not text:
            return None
        return _parse_date_text(text) if len(text) <= 256 else _parse_date_text.__wrapped__(text)
    if isinstance(value, datetime):
        return value.date()
    if isinstance(value, date):
        return value
    raw_text = str(value).strip()
    return _parse_date_text(raw_text) if len(raw_text) <= 256 else _parse_date_text.__wrapped__(raw_text)


@lru_cache(maxsize=65536)
def _parse_date_text(raw_text: str) -> date | None:
    """Dates are immutable; bound the cache across repeated passes and uploads."""
    if not raw_text:
        return None
    try:
        return datetime.fromisoformat(raw_text.replace("Z", "+00:00")).date()
    except ValueError:
        pass
    text = raw_text
    text = re.sub(r"年|/|\.", "-", text)
    text = re.sub(r"月", "-", text)
    text = re.sub(r"日", "", text).strip(" -")
    try:
        return datetime.fromisoformat(text.replace("Z", "+00:00")).date()
    except ValueError:
        pass
    for fmt in ("%Y-%m-%d %H:%M:%S.%f", "%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M", "%Y-%m-%d", "%Y-%m", "%Y%m%d"):
        try:
            return datetime.strptime(text, fmt).date()
        except ValueError:
            continue
    return None


def parse_number(value: Any) -> float | None:
    if value in (None, "") or isinstance(value, bool):
        return None
    if isinstance(value, (int, float)):
        number = float(value)
        return number if math.isfinite(number) else None
    text = str(value).strip()
    if not text or text.lower() in {"null", "none", "nan", "-", "--"}:
        return None
    negative = text.startswith("(") and text.endswith(")")
    percent = text.endswith("%")
    text = re.sub(r"[,%￥¥$€£\s]", "", text.strip("()"))
    try:
        number = float(text)
    except ValueError:
        return None
    if negative:
        number = -number
    if percent:
        number /= 100
    return number if math.isfinite(number) else None


def infer_schema(records: list[dict[str, Any]]) -> dict[str, Any]:
    columns = list(records[0].keys())
    sample = records[:500]
    result = []
    for column in columns:
        values = [row.get(column) for row in sample if row.get(column) not in (None, "")]
        date_hits = sum(parse_date(value) is not None for value in values)
        numeric_hits = sum(parse_number(value) is not None for value in values)
        threshold = max(2, math.ceil(len(values) * 0.7)) if values else 2
        kind = "text"
        if date_hits >= threshold:
            kind = "date"
        elif numeric_hits >= threshold:
            kind = "number"
        result.append({"name": column, "type": kind})

    date_columns = [item["name"] for item in result if item["type"] == "date"]
    numeric_columns = [item["name"] for item in result if item["type"] == "number"]
    text_columns = [item["name"] for item in result if item["type"] == "text"]
    return {
        "columns": result,
        "suggested": {
            "dateColumn": date_columns[0] if date_columns else (columns[0] if columns else None),
            "metricColumn": numeric_columns[0] if numeric_columns else None,
            "dimensions": text_columns[:1],
        },
    }


def _period_key(value: date, grain: str) -> tuple[int, str, int]:
    if grain == "day":
        return value.toordinal(), value.isoformat(), 0
    if grain == "month":
        index = value.year * 12 + value.month - 1
        return index, f"{value.year:04d}-{value.month:02d}", 12
    if grain == "quarter":
        quarter = (value.month - 1) // 3 + 1
        index = value.year * 4 + quarter - 1
        return index, f"{value.year:04d}-Q{quarter}", 4
    if grain == "year":
        return value.year, f"{value.year:04d}", 1
    raise ValueError("时间粒度必须是 day、month、quarter 或 year")


def _comparison_keys(period_index: int, period_label: str, grain: str) -> tuple[int, int]:
    if grain == "day":
        current = datetime.strptime(period_label, "%Y-%m-%d").date()
        try:
            last_year = current.replace(year=current.year - 1)
        except ValueError:
            last_year = current.replace(year=current.year - 1, day=28)
        return period_index - 1, last_year.toordinal()
    yoy_lag = {"month": 12, "quarter": 4, "year": 1}[grain]
    return period_index - 1, period_index - yoy_lag


def _rate(current: float | None, base: float | None) -> float | None:
    if current is None or base is None or base == 0:
        return None
    return (current - base) / abs(base)


def _aggregate(items: list[float], method: str) -> float:
    if method == "sum":
        return sum(items)
    if method == "average":
        return sum(items) / len(items)
    if method == "count":
        return float(len(items))
    raise ValueError("汇总方式必须是 sum、average 或 count")


def analyze(
    records: list[dict[str, Any]],
    *,
    date_column: str,
    metric_column: str,
    dimensions: list[str] | None = None,
    grain: str = "month",
    aggregation: str = "sum",
) -> dict[str, Any]:
    if not records:
        raise ValueError("没有可分析的数据")
    columns = set(records[0])
    count_rows = metric_column == ROW_COUNT_METRIC or aggregation == "count"
    if date_column not in columns:
        raise ValueError("日期列不存在")
    if not count_rows and metric_column not in columns:
        raise ValueError("指标列不存在")
    if metric_column == ROW_COUNT_METRIC:
        aggregation = "count"
    dimensions = dimensions or []
    unknown = [name for name in dimensions if name not in columns]
    if unknown:
        raise ValueError(f"分项字段不存在：{', '.join(unknown)}")

    grouped_values: dict[tuple[int, tuple[str, ...]], list[float]] = defaultdict(list)
    labels: dict[int, str] = {}
    valid_rows = 0
    for row in records:
        parsed_date = parse_date(row.get(date_column))
        parsed_metric = 1.0 if count_rows else parse_number(row.get(metric_column))
        if parsed_date is None or parsed_metric is None:
            continue
        period_index, period_label, _ = _period_key(parsed_date, grain)
        dimension_key = tuple(str(row.get(name) or "未分类").strip() or "未分类" for name in dimensions)
        grouped_values[(period_index, dimension_key)].append(parsed_metric)
        labels[period_index] = period_label
        valid_rows += 1

    if not grouped_values:
        raise ValueError("所选日期列或指标列没有可计算的数据")

    grouped = {key: _aggregate(values, aggregation) for key, values in grouped_values.items()}
    periods = sorted(labels)
    latest_index = periods[-1]
    overall: dict[int, float] = defaultdict(float)
    for (period_index, _), value in grouped.items():
        overall[period_index] += value

    trend = []
    for period_index in periods:
        current = overall[period_index]
        previous_index, yoy_index = _comparison_keys(period_index, labels[period_index], grain)
        previous = overall.get(previous_index)
        yoy_base = overall.get(yoy_index)
        trend.append({
            "period": labels[period_index],
            "value": current,
            "previousValue": previous,
            "momRate": _rate(current, previous),
            "yoyValue": yoy_base,
            "yoyRate": _rate(current, yoy_base),
        })

    detail = []
    for (period_index, dimension_key), current in sorted(grouped.items(), key=lambda item: (item[0][0], item[0][1]), reverse=True):
        previous_index, yoy_index = _comparison_keys(period_index, labels[period_index], grain)
        previous = grouped.get((previous_index, dimension_key))
        yoy_base = grouped.get((yoy_index, dimension_key))
        row = {
            "period": labels[period_index],
            "value": current,
            "previousValue": previous,
            "momRate": _rate(current, previous),
            "yoyValue": yoy_base,
            "yoyRate": _rate(current, yoy_base),
        }
        for name, value in zip(dimensions, dimension_key):
            row[name] = value
        detail.append(row)

    breakdown = [row for row in detail if row["period"] == labels[latest_index]]
    breakdown.sort(key=lambda row: row["value"], reverse=True)
    current = overall[latest_index]
    previous_index, yoy_index = _comparison_keys(latest_index, labels[latest_index], grain)
    previous = overall.get(previous_index)
    yoy_base = overall.get(yoy_index)
    return {
        "summary": {
            "latestPeriod": labels[latest_index],
            "value": current,
            "previousValue": previous,
            "momRate": _rate(current, previous),
            "yoyValue": yoy_base,
            "yoyRate": _rate(current, yoy_base),
        },
        "trend": trend,
        "breakdown": breakdown,
        "detail": detail[:5000],
        "dimensions": dimensions,
        "quality": {
            "totalRows": len(records),
            "validRows": valid_rows,
            "skippedRows": len(records) - valid_rows,
            "truncatedDetail": len(detail) > 5000,
        },
    }


TOPUP_BUSINESS_TYPES = {"micro_topup", "qinghai_topup"}
BUSINESS_TYPES = {"rights_product", "rights_retention", "rights_refund", "micro_topup", "qinghai_topup", "manager_topup"}


BUSINESS_FIELD_ALIASES = {
    "rights_refund": {
        "product": ["办理业务名称", "产品名称"],
        "phone": ["受理号码（业务号码）", "受理号码", "业务号码", "办理号码", "手机号", "手机号码", "用户号码", "退费号码", "退款号码"],
        "amount": ["充值金额", "退费金额"],
        "registered_date": ["统计日期", "受理日期", "退费登记日期", "退款登记日期", "退费时间", "退费日期", "退款时间", "退款日期"],
        "original_date": ["办理时间", "原办理时间"],
    },
    "rights_product": {
        "product": ["产品名称", "权益产品", "产品"],
        "distributor": ["分销商", "代理商", "销售商"],
        "phone": ["手机号", "手机号码", "用户号码", "用户手机号", "联系电话", "充值号码", "充值账号"],
        "status": ["状态", "业务状态", "新增留存"],
    },
    "rights_retention": {
        "cohort_month": ["办理月份", "办理月", "业务月份", "发展月份"],
        "retention_month": ["留存月份", "留存月", "观察月份", "统计月份"],
        "phone": ["手机号", "手机号码", "用户号码", "用户手机号", "受理号码（业务号码）", "受理号码", "联系电话", "充值号码", "充值账号"],
        "product": ["产品名称", "权益产品", "产品类型", "产品"],
        "retained_count": ["留存量", "留存笔数", "留存用户数", "下发量"],
        "base_count": ["办理量", "办理笔数", "基准办理量", "发展量"],
    },
    "micro_topup": {
        "order_id": ["订单号", "订单编号", "商户订单号", "平台订单号", "交易订单号", "交易流水号", "流水号"],
        "phone": ["充值账号", "手机号", "手机号码", "业务号码", "受理号码"],
        "distributor": ["分销商", "代理商", "渠道"],
        "amount": ["充值金额", "实付金额", "订单金额", "支付金额", "销售价", "销售价格", "售价", "面值(元)", "面值"],
        "sales_price": ["销售价", "销售价格", "售价", "成交价", "实收金额"],
        "purchase_price": ["进货价", "进货价格", "采购价", "采购价格", "成本价", "成本金额"],
        "face_value": ["面值(元)", "充值面值", "面值"],
        "purchase_channel": ["进货渠道", "采购渠道", "供货渠道", "上游渠道"],
    },
    "qinghai_topup": {
        "order_id": ["订单号", "订单编号", "商户订单号", "平台订单号", "交易订单号", "交易流水号", "流水号"],
        "phone": ["充值账号", "手机号", "手机号码", "业务号码", "受理号码"],
        "distributor": ["分销商", "代理商", "渠道"],
        "amount": ["充值金额", "实付金额", "订单金额", "支付金额", "销售价", "销售价格", "售价", "面值(元)", "面值"],
        "sales_price": ["销售价", "销售价格", "售价", "成交价", "实收金额"],
        "purchase_price": ["进货价", "进货价格", "采购价", "采购价格", "成本价", "成本金额"],
        "face_value": ["面值(元)", "充值面值", "面值"],
        "purchase_channel": ["进货渠道", "采购渠道", "供货渠道", "上游渠道"],
    },
    "manager_topup": {
        "order_id": ["订单号", "订单编号", "商户订单号", "平台订单号", "交易订单号", "交易流水号", "流水号"],
        "phone": ["手机号", "手机号码", "充值账号", "业务号码", "受理号码"],
        "face_value": ["话费金额(元)", "话费金额", "充值面值", "面值(元)", "面值"],
        "transaction_time": ["支付时间", "话费充值时间", "充值时间", "接单时间"],
        "city": ["地市", "城市", "地区"],
        "manager": ["客户经理", "经理姓名", "经理"],
        "amount": ["充值金额", "实付金额", "订单金额", "支付金额", "金额"],
    },
}

BUSINESS_REQUIRED_FIELDS = {
    "rights_refund": ["product", "phone", "amount", "registered_date", "original_date"],
    "rights_product": ["product"],
    "rights_retention": ["cohort_month", "retention_month", "product", "retained_count"],
    "micro_topup": ["distributor", "amount", "face_value", "purchase_channel"],
    "qinghai_topup": ["distributor", "amount", "face_value", "purchase_channel"],
    "manager_topup": ["city", "manager", "amount"],
}


def _normalized_header(value: Any) -> str:
    return re.sub(r"[\s_·.()（）\-]", "", str(value).lower())


def _guess_header(columns: list[str], aliases: list[str]) -> str | None:
    normalized = {column: _normalized_header(column) for column in columns}
    for alias in aliases:
        target = _normalized_header(alias)
        for column, value in normalized.items():
            if value == target:
                return column
    for alias in aliases:
        target = _normalized_header(alias)
        for column, value in normalized.items():
            if target in value:
                return column
    return None


def infer_business_mapping(records: list[dict[str, Any]], preferred_type: str | None = None) -> dict[str, Any] | None:
    """按固定表头识别固定业务类型；更具体的话费业务优先于权益产品。"""
    if not records:
        return None
    columns = list(records[0])
    date_column = _guess_header(columns, ["接单时间", "办理时间", "充值时间", "订单时间", "创建时间", "日期", "时间"])
    if not date_column:
        date_column = infer_schema(records)["suggested"].get("dateColumn")
    business_types = (preferred_type,) if preferred_type in BUSINESS_TYPES else ("rights_retention", "micro_topup", "qinghai_topup", "manager_topup", "rights_product")
    for business_type in business_types:
        fields = {
            key: _guess_header(columns, aliases)
            for key, aliases in BUSINESS_FIELD_ALIASES[business_type].items()
        }
        if business_type in TOPUP_BUSINESS_TYPES:
            fields['raw_amount'] = _guess_header(columns, ['充值金额', '实付金额', '订单金额', '支付金额'])
        if business_type == "micro_topup" and fields.get("sales_price"):
            fields["amount"] = fields["sales_price"]
        if business_type == "qinghai_topup" and fields.get("face_value"):
            fields["amount"] = fields["face_value"]
        if business_type == "manager_topup" and fields.get("face_value"):
            fields["amount"] = fields["face_value"]
        if business_type == "rights_retention":
            aggregate_ready = all(fields.get(key) for key in BUSINESS_REQUIRED_FIELDS[business_type])
            phone_detail_ready = bool(fields.get("phone") and preferred_type == "rights_retention")
            if not aggregate_ready and not phone_detail_ready:
                continue
            effective_date = fields.get("cohort_month") or fields.get("retention_month") or ""
            return {"businessType": business_type, "dateColumn": effective_date, "fields": fields,
                    "retentionInputMode": "phone_detail" if phone_detail_ready else "aggregate"}
        if all(fields.get(key) for key in BUSINESS_REQUIRED_FIELDS[business_type]):
            effective_date = fields.get("cohort_month") if business_type == "rights_retention" else fields.get("registered_date") if business_type == "rights_refund" else date_column
            if effective_date:
                return {"businessType": business_type, "dateColumn": effective_date, "fields": fields}
    return None


def precise_number(value):
    """Decimal parsing, same accepted syntax as parse_number; no per-row rounding."""
    if value is None or isinstance(value, bool):
        return None
    return _precise_text(str(value).strip())


@lru_cache(maxsize=32768)
def _precise_text(text):
    if not text or text.lower() in {'null', 'none', 'nan', '-', '--'}:
        return None
    negative = text.startswith('(') and text.endswith(')')
    percent = text.endswith('%')
    text = re.sub(r"[,%￥¥$€£\s]", "", text.strip('()'))
    try:
        value = Decimal(text)
    except InvalidOperation:
        return None
    if not value.is_finite() or not math.isfinite(float(value)):
        return None
    return (-value if negative else value) / (100 if percent else 1)


def _json_numbers(value):
    if isinstance(value, Decimal): return float(value)
    if isinstance(value, dict): return {k: _json_numbers(v) for k, v in value.items()}
    if isinstance(value, (list, tuple)): return [_json_numbers(v) for v in value]
    return value


def _prepare_business_measures(records, business_type, date_column, fields):
    """Compute each row once; day/month/year aggregations share these exact measures."""
    from business_rules import rule_selector
    select_rules = rule_selector()
    rules = select_rules()
    dimensions = {'rights_product':['product'], 'micro_topup':['distributor','face_value'],
                  'qinghai_topup':['distributor','face_value'], 'manager_topup':['city','manager']}[business_type]
    amount_key = fields.get('sales_price') or fields.get('amount') if business_type == 'micro_topup' else fields.get('amount')
    sales_key = fields.get('sales_price') or amount_key
    purchase_key = fields.get('purchase_price')
    prepared, channel_cache, profit_excluded_cache = [], {}, {}
    for source_index, row in enumerate(records):
        parsed = parse_date(row.get(date_column))
        if parsed is None: continue
        if business_type == 'rights_product' and excluded_rights_product(row.get(fields.get('product'))):
            continue
        rules = select_rules(parsed) if select_rules.is_temporal else rules
        distributor = str(row.get(fields.get('distributor')) or '未分类').strip() or '未分类'
        purchase_channel = str(row.get(fields.get('purchase_channel')) or '').strip()
        amount_source, multiplier = amount_key, Decimal(1)
        if business_type == 'qinghai_topup':
            amounts = rules['qinghaiAmounts']
            override = next((v for v in amounts['distributors'] if v['distributor'] == distributor), {})
            source = override.get('source', amounts['defaultSource'])
            amount_source = fields.get(source) or (amount_key if source == 'face_value' else None)
            multiplier = Decimal(str(override.get('multiplier', 1)))
        amount = precise_number(row.get(amount_source)) if amount_source else None
        if amount is not None: amount *= multiplier
        profit, invalid_profit, missing_channel = None, False, False
        if business_type in TOPUP_BUSINESS_TYPES:
            sales = precise_number(row.get(sales_key)) if sales_key else None
            purchase = precise_number(row.get(purchase_key)) if purchase_key else None
            profit_rules = rules['profitRules']
            if sales is None or purchase is None:
                invalid_profit = True
            else:
                normalized_distributor = re.sub(r'\s+', '', distributor).lower()
                direct = business_type == 'micro_topup' and normalized_distributor in {re.sub(r'\s+', '', v).lower() for v in profit_rules['directDistributors']}
                if direct:
                    profit = sales - purchase
                elif not purchase_channel:
                    missing_channel = True
                else:
                    if (id(rules),purchase_channel) not in channel_cache:
                        normalized = re.sub(r'\s+', '', purchase_channel).lower()
                        channel_cache[(id(rules),purchase_channel)] = any(re.sub(r'\s+', '', v).lower() in normalized for v in profit_rules['directChannelKeywords']) or (profit_rules['qinghaiExempt'] and matches_purchase_channel(purchase_channel, rules['purchaseChannelKeywords']['qinghai_topup']))
                    profit = sales - purchase if channel_cache[(id(rules),purchase_channel)] else sales - purchase - sales * Decimal(str(profit_rules['deductionRate']))
                if profit is not None:
                    excluded_profit = profit_excluded_cache.get(id(rules))
                    if excluded_profit is None:
                        excluded_profit = profit_excluded_cache[id(rules)] = {
                            re.sub(r'\s+', '', value).lower()
                            for value in (profit_rules.get('profitExcludedDistributors') or ())}
                    if excluded_profit and normalized_distributor in excluded_profit:
                        profit = None
        def dimension_value(key, raw):
            text = str(raw or '').strip() or '未分类'
            if business_type == 'rights_product' and key == 'product':
                return normalize_rights_product(text)
            return text
        prepared.append({'sourceIndex':source_index,'phone':str(row.get(fields.get('phone')) or ''),'date':parsed, 'dimensions':tuple(dimension_value(k, row.get(fields[k])) for k in dimensions),
                         'distributor':distributor, 'face':str(row.get(fields.get('face_value')) or '未分类').strip() or '未分类',
                         'channel':purchase_channel or '未分类', 'amount':amount, 'profit':profit,
                         'invalidProfit':invalid_profit, 'missingChannel':missing_channel})
    return prepared


def aggregate_business_measures(points):
    """Lossless daily dimension buckets; raw points stay available for drill-down."""
    groups={}
    for point in points:
        key=(point['date'],point['dimensions'],point['distributor'],point['face'],point['channel'])
        if key not in groups:
            groups[key]={**point,'count':0,'amount':None,'profit':None,'invalidAmountRows':0,
                         'invalidProfit':0,'missingChannel':0,'profitValidRows':0}
        group=groups[key];group['count']+=1
        if point['amount'] is None: group['invalidAmountRows']+=1
        else: group['amount']=(group['amount'] or Decimal(0))+point['amount']
        if point['profit'] is not None:
            group['profit']=(group['profit'] or Decimal(0))+point['profit'];group['profitValidRows']+=1
        group['invalidProfit']+=int(point['invalidProfit']);group['missingChannel']+=int(point['missingChannel'])
    return list(groups.values())


def prepare_business_measures(records, business_type, date_column, fields, persistent=False, aggregate=False):
    if not persistent:
        result=_prepare_business_measures(records, business_type, date_column, fields)
        return aggregate_business_measures(result) if aggregate else result
    from calculation_cache import get_or_build
    from business_rules import load_rules
    import configuration_store
    import hashlib
    timeline = configuration_store.Timeline()
    months = defaultdict(list)
    for row in records:
        parsed = parse_date(row.get(date_column))
        if parsed: months[parsed.isoformat()[:7]].append(row)
    points = []
    for month, rows in months.items():
        columns=['sourceIndex','phone','date','dimensions','distributor','face','channel','amount','profit','invalidProfit','missingChannel']+(['count','invalidAmountRows','profitValidRows'] if aggregate else [])
        def build():
            result=_prepare_business_measures(rows,business_type,date_column,fields)
            if aggregate: result=aggregate_business_measures(result)
            return [[str(p[k]) if k in ('date','amount','profit') and p[k] is not None else p[k] for k in columns] for p in result]
        selected_rules = load_rules(month+'-01')
        used_rules = ({'profitRules':selected_rules['profitRules'],'purchaseChannelKeywords':selected_rules['purchaseChannelKeywords'],
                       **({'qinghaiAmounts':selected_rules['qinghaiAmounts']} if business_type=='qinghai_topup' else {})}
                      if business_type in TOPUP_BUSINESS_TYPES else {})
        membership=hashlib.sha256();sources={};complete_sources=True
        for row in rows:
            source=row.get('__source__') or {}
            if not source.get('sourceHash'):
                complete_sources=False;break
            source_id=source['datasetId'];sources[source_id]=source['sourceHash']
            membership.update(source_id.encode());membership.update(str(source['record']).encode());membership.update(b'|')
        source_key=[sources,membership.hexdigest()] if complete_sources else rows
        from channel_filter import WHITELIST_PATH
        import json
        whitelist=timeline.at(month+'-01')['settings'].get('whitelist') or json.loads(WHITELIST_PATH.read_text(encoding='utf-8'))
        used_rules['whitelist']=[whitelist.get(business_type),whitelist.get('aliases',{}).get(business_type)]
        if business_type=='qinghai_topup':
            from storage import get_business_revision
            used_rules['managerSource']=get_business_revision('manager_topup')
            used_rules['allocation']=selected_rules['changchuan']
        cached = get_or_build(('aggregates:' if aggregate else 'measures:')+business_type+':'+month,
                              [fields,date_column,source_key,used_rules],build)
        for values in cached:
            point=dict(zip(columns,values))
            points.append({**point,'date':date.fromisoformat(point['date']),
                           'dimensions':tuple(point['dimensions']),
                           'amount':Decimal(point['amount']) if point['amount'] is not None else None,
                           'profit':Decimal(point['profit']) if point['profit'] is not None else None})
    return points


def business_report(
    records: list[dict[str, Any]],
    *,
    business_type: str,
    date_column: str,
    fields: dict[str, str],
    grain: str,
    date_from: str | None = None,
    date_to: str | None = None,
    distributor_filter: str | None = None,
    prepared: list[dict] | None = None,
) -> dict[str, Any]:
    """生成权益产品、小额话费、青海话费或客户经理话费的日/季/年度报表。"""
    if business_type not in BUSINESS_TYPES:
        raise ValueError("未知的业务类型")
    if grain not in {"day", "month", "quarter", "year"}:
        raise ValueError("业务报表只支持按天、月、季度或年度")
    if not records:
        raise ValueError("没有可生成报表的数据")
    columns = set(records[0])
    if date_column not in columns:
        raise ValueError("日期列不存在")
    required = {
        "rights_product": ["product"],
        "micro_topup": ["distributor", "amount", "face_value", "purchase_channel"],
        "qinghai_topup": ["distributor", "amount", "face_value", "purchase_channel"],
        "manager_topup": ["city", "manager", "amount"],
    }[business_type]
    missing = [key for key in required if not fields.get(key) or fields[key] not in columns]
    if missing:
        raise ValueError(f"报表字段未配置完整：{', '.join(missing)}")

    dimension_keys = {
        "rights_product": ["product"],
        "micro_topup": ["distributor", "face_value"],
        "qinghai_topup": ["distributor", "face_value"],
        "manager_topup": ["city", "manager"],
    }[business_type]
    amount_key = (
        fields.get("sales_price") or fields.get("amount")
        if business_type == "micro_topup"
        else fields.get("amount")
    )
    measure_factory = lambda: {"count": 0.0, "amount": Decimal(0), "profit": Decimal(0), "profitValidRows": 0.0}
    grouped: dict[tuple[int, tuple[str, ...]], dict[str, float]] = defaultdict(measure_factory)
    distributor_totals: dict[tuple[int, tuple[str, ...]], dict[str, float]] = defaultdict(measure_factory)
    channel_faces: dict[tuple[int, tuple[str, ...]], dict[str, float]] = defaultdict(measure_factory)
    labels: dict[int, str] = {}
    valid_rows = 0
    invalid_amount_rows = 0
    invalid_profit_rows = 0
    missing_profit_channel_rows = 0
    start_date = parse_date(date_from) if date_from else None
    end_date = parse_date(date_to) if date_to else None
    if start_date and end_date and start_date > end_date:
        raise ValueError("开始日期不能晚于结束日期")

    prepared = prepared if prepared is not None else prepare_business_measures(records, business_type, date_column, fields)
    for point in prepared:
        parsed_date = point['date']
        if start_date and parsed_date < start_date: continue
        if end_date and parsed_date > end_date: continue
        if business_type in TOPUP_BUSINESS_TYPES and distributor_filter and point['distributor'] != distributor_filter: continue
        period_index, period_label, _ = _period_key(parsed_date, grain)
        dimensions = point['dimensions']
        row_count=point.get('count',1)
        grouped[(period_index, dimensions)]['count'] += row_count
        amount = point['amount']
        if amount_key:
            invalid_amount_rows += point.get('invalidAmountRows',int(amount is None))
            if amount is not None: grouped[(period_index, dimensions)]['amount'] += amount
        if business_type in TOPUP_BUSINESS_TYPES:
            distributor, face_value, purchase_channel = point['distributor'], point['face'], point['channel']
            for target in (distributor_totals[(period_index,(distributor,))], channel_faces[(period_index,(purchase_channel,face_value))]):
                target['count'] += row_count
                if amount is not None: target['amount'] += amount
            invalid_profit_rows += int(point['invalidProfit'])
            missing_profit_channel_rows += int(point['missingChannel'])
            if point['profit'] is not None:
                for target in (grouped[(period_index,dimensions)], distributor_totals[(period_index,(distributor,))], channel_faces[(period_index,(purchase_channel,face_value))]):
                    target['profit'] += point['profit']
                    target['profitValidRows'] += point.get('profitValidRows',1)
        labels[period_index] = period_label
        valid_rows += row_count

    if not grouped:
        raise ValueError("日期列中没有可生成报表的数据")

    detail: list[dict[str, Any]] = []
    detail_items = sorted(
        grouped.items(),
        key=lambda item: (
            item[0][0],
            item[1]["amount"] if amount_key else item[1]["count"],
            item[1]["count"],
            item[0][1],
        ),
        reverse=True,
    )
    for (period_index, dimensions), measures in detail_items:
        previous_index, yoy_index = _comparison_keys(period_index, labels[period_index], grain)
        previous = grouped.get((previous_index, dimensions), {})
        yoy = grouped.get((yoy_index, dimensions), {})
        item: dict[str, Any] = {
            "period": labels[period_index],
            "count": measures["count"],
            "previousCount": previous.get("count"),
            "countPeriodRate": _rate(measures["count"], previous.get("count")),
            "yoyCount": yoy.get("count"),
            "countYoyRate": _rate(measures["count"], yoy.get("count")),
        }
        for key, value in zip(dimension_keys, dimensions):
            item[key] = value
        if amount_key:
            item.update({
                "amount": measures["amount"],
                "previousAmount": previous.get("amount"),
                "amountPeriodRate": _rate(measures["amount"], previous.get("amount")),
                "yoyAmount": yoy.get("amount"),
                "amountYoyRate": _rate(measures["amount"], yoy.get("amount")),
            })
        if business_type in TOPUP_BUSINESS_TYPES:
            current_profit = measures["profit"] if measures["profitValidRows"] else None
            previous_profit = previous.get("profit") if previous.get("profitValidRows") else None
            yoy_profit = yoy.get("profit") if yoy.get("profitValidRows") else None
            item.update({
                "profit": current_profit,
                "previousProfit": previous_profit,
                "profitPeriodRate": _rate(current_profit, previous_profit),
                "yoyProfit": yoy_profit,
                "profitYoyRate": _rate(current_profit, yoy_profit),
            })
        detail.append(item)

    periods = sorted(labels)
    latest_index = periods[-1]
    previous_index, yoy_index = _comparison_keys(latest_index, labels[latest_index], grain)

    by_period: dict[int, dict[str, float]] = defaultdict(measure_factory)
    for (period_index, _), measures in grouped.items():
        totals = by_period[period_index]
        for measure in ("count", "amount", "profit", "profitValidRows"):
            totals[measure] += measures[measure]

    def total(period_index: int, measure: str) -> float | None:
        values = by_period.get(period_index)
        return values[measure] if values is not None else None

    def profit_total(period_index: int) -> float | None:
        values = by_period.get(period_index)
        return values["profit"] if values and values["profitValidRows"] > 0 else None

    latest_count = total(latest_index, "count") or 0.0
    previous_count = total(previous_index, "count")
    yoy_count = total(yoy_index, "count")
    summary: dict[str, Any] = {
        "latestPeriod": labels[latest_index],
        "count": latest_count,
        "previousCount": previous_count,
        "countPeriodRate": _rate(latest_count, previous_count),
        "yoyCount": yoy_count,
        "countYoyRate": _rate(latest_count, yoy_count),
        "value": latest_count,
        "previousValue": previous_count,
        "momRate": _rate(latest_count, previous_count),
        "yoyValue": yoy_count,
        "yoyRate": _rate(latest_count, yoy_count),
    }
    if amount_key:
        latest_amount = total(latest_index, "amount") or 0.0
        previous_amount = total(previous_index, "amount")
        yoy_amount = total(yoy_index, "amount")
        summary.update({
            "amount": latest_amount,
            "previousAmount": previous_amount,
            "amountPeriodRate": _rate(latest_amount, previous_amount),
            "yoyAmount": yoy_amount,
            "amountYoyRate": _rate(latest_amount, yoy_amount),
            "value": latest_amount,
            "previousValue": previous_amount,
            "momRate": _rate(latest_amount, previous_amount),
            "yoyValue": yoy_amount,
            "yoyRate": _rate(latest_amount, yoy_amount),
        })
    if business_type in TOPUP_BUSINESS_TYPES:
        latest_profit = profit_total(latest_index)
        previous_profit = profit_total(previous_index)
        yoy_profit = profit_total(yoy_index)
        summary.update({
            "profit": latest_profit,
            "previousProfit": previous_profit,
            "profitPeriodRate": _rate(latest_profit, previous_profit),
            "yoyProfit": yoy_profit,
            "profitYoyRate": _rate(latest_profit, yoy_profit),
        })

    period_totals: list[dict[str, Any]] = []
    for period_index in sorted(labels, reverse=True):
        previous_period_index, yoy_period_index = _comparison_keys(period_index, labels[period_index], grain)
        period_count = total(period_index, "count") or 0.0
        previous_period_count = total(previous_period_index, "count")
        yoy_period_count = total(yoy_period_index, "count")
        period_row: dict[str, Any] = {
            "period": labels[period_index],
            "count": period_count,
            "previousCount": previous_period_count,
            "countPeriodRate": _rate(period_count, previous_period_count),
            "yoyCount": yoy_period_count,
            "countYoyRate": _rate(period_count, yoy_period_count),
        }
        if amount_key:
            period_amount = total(period_index, "amount") or 0.0
            previous_period_amount = total(previous_period_index, "amount")
            yoy_period_amount = total(yoy_period_index, "amount")
            period_row.update({
                "amount": period_amount,
                "previousAmount": previous_period_amount,
                "amountPeriodRate": _rate(period_amount, previous_period_amount),
                "yoyAmount": yoy_period_amount,
                "amountYoyRate": _rate(period_amount, yoy_period_amount),
            })
        if business_type in TOPUP_BUSINESS_TYPES:
            period_profit = profit_total(period_index)
            previous_period_profit = profit_total(previous_period_index)
            yoy_period_profit = profit_total(yoy_period_index)
            period_row.update({
                "profit": period_profit,
                "previousProfit": previous_period_profit,
                "profitPeriodRate": _rate(period_profit, previous_period_profit),
                "yoyProfit": yoy_period_profit,
                "profitYoyRate": _rate(period_profit, yoy_period_profit),
            })
        period_totals.append(period_row)

    sections: dict[str, list[dict[str, Any]]] = {}
    if business_type in TOPUP_BUSINESS_TYPES:
        def simple_rows(source: dict[tuple[int, tuple[str, ...]], dict[str, float]], names: list[str]) -> list[dict[str, Any]]:
            rows: list[dict[str, Any]] = []
            source_items = sorted(
                source.items(),
                key=lambda item: (item[0][0], item[1]["amount"], item[1]["count"], item[0][1]),
                reverse=True,
            )
            for (period_index, dimensions), measures in source_items:
                row: dict[str, Any] = {
                    "period": labels[period_index],
                    "count": measures["count"],
                    "amount": measures["amount"],
                    "profit": measures["profit"] if measures["profitValidRows"] else None,
                }
                for name, value in zip(names, dimensions):
                    row[name] = value
                rows.append(row)
            return rows

        sections = {
            "distributorTotals": simple_rows(distributor_totals, ["distributor"]),
            "distributorFaces": [
                {key: value for key, value in row.items() if key in {"period", "distributor", "face_value", "count", "amount", "profit"}}
                for row in detail
            ],
            "channelFaces": simple_rows(channel_faces, ["purchase_channel", "face_value"]),
        }

    return _json_numbers({
        "businessType": business_type,
        "grain": grain,
        "summary": summary,
        "periodTotals": period_totals,
        "detail": detail[:10000],
        "sections": sections,
        "quality": {
            "totalRows": len(records),
            "validRows": valid_rows,
            "skippedRows": len(records) - valid_rows,
            "invalidAmountRows": invalid_amount_rows,
            "amountSourceWarning": ("此批数据缺少销售价字段，当前金额使用旧金额字段，请补充销售价后再用于小额话费对账。"
                                    if business_type == 'micro_topup' and not fields.get('sales_price') else ''),
            "profitValidRows": valid_rows - invalid_profit_rows - missing_profit_channel_rows if business_type in TOPUP_BUSINESS_TYPES else 0,
            "invalidProfitRows": invalid_profit_rows if business_type in TOPUP_BUSINESS_TYPES else 0,
            "missingProfitChannelRows": missing_profit_channel_rows if business_type in TOPUP_BUSINESS_TYPES else 0,
            "truncatedDetail": len(detail) > 10000,
        },
    })
