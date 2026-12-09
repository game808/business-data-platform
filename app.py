from __future__ import annotations

import calendar
import hashlib
import json
import os
import re
import threading
import uuid
import settlement
import account_store
from account_http import AccountAccess, PUBLIC_WRITES
import configuration
import profile_settings
import upload_progress
from web_next import serve_next, embed_module_html
import http_routes
import rights_profit
import rights_forecast
import rights_penalties
from voucher_recognition import recognize_voucher
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlencode, urlparse
from zoneinfo import ZoneInfo

from analytics import ROW_COUNT_METRIC, TOPUP_BUSINESS_TYPES, business_report, infer_business_mapping, infer_schema, parse_date, parse_number, read_table
from channel_filter import FILTERED_TYPES, MIXED_TOPUP_TYPE, WHITELIST_PATH, filter_channels
from refund_sync import build_cohort_overview, build_refund_summary, phone_key, product_names
from storage import delete_dataset, find_dataset_by_hash, get_dataset, get_dataset_revision, init_storage, list_datasets, save_dataset, update_dataset_hashes
from storage import delete_datasets, list_deletion_backups, restore_deletion_backup
from storage import list_refund_reviews, save_refund_review
from business_rules import load_rules
from web_security import page_csp
from xlsx_export import build_manager_monthly_xlsx, build_micro_topup_monthly_xlsx


from app_paths import resource_root, web_root, source_revision
RUNTIME_SOURCE_REVISION = source_revision()
ROOT = resource_root()
WEB_ROOT = web_root()
MAX_UPLOAD_BYTES = 100 * 1024 * 1024
DASHBOARD_TYPES = ("rights_product", "micro_topup", "qinghai_topup", "manager_topup")
UPLOAD_BUSINESS_TYPES = {
    "rights_product", "rights_retention", "rights_refund",
    "micro_topup", "qinghai_topup", "manager_topup", MIXED_TOPUP_TYPE,
}
UPLOAD_SLOT = threading.BoundedSemaphore(1)



from dashboards import (
    MAPPING_VERSION,
    _aggregate_standardized_rows,
    _build_rights_retention,
    _cached_business_analysis,
    _cached_latest_dashboard,
    _combine_business_datasets,
    _dataset_response,
    _detect_upload_business_type,
    _distributor_period_tables,
    _embedded_rights_retention,
    _entity_tables,
    _filename_business_type,
    _fixed_dashboard,
    _latest_dashboard,
    _manual_entry_record,
    _monthly_dataset_groups,
    _monthly_distributor_faces,
    _records_content_hash,
    _split_qinghai_changchuan,
    _standardize_analysis_rows,
    _standardize_business_rows,
    _statistics_records,
    _topup_distribution,
)


class DashboardHandler(AccountAccess, BaseHTTPRequestHandler):
    server_version = "GrowthDashboard/1.0"

    def setup(self):
        super().setup()
        self.connection.settimeout(60)

    def _trusted_request(self, write=False):
        host = self.headers.get("Host", "")
        port = self.server.server_port
        allowed = {f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"}
        address = self.server.server_address[0]
        if address not in {"0.0.0.0", "::"}:
            allowed.add(f"{address}:{port}")
        origin = self.headers.get("Origin")
        valid = host in allowed and (origin is None or origin == "http://" + host)
        if write:
            valid = valid and self.headers.get("X-Dashboard-Request") == "1"
        if not valid:
            self.close_connection = True
            self._error(403, "请求来源无效，请刷新本地平台页面后重试")
        return valid

    def log_message(self, format: str, *args) -> None:
        print(f"[{self.log_date_time_string()}] {format % args}")

    def _send(self, status: int, payload: bytes, content_type: str, headers: dict[str, str] | None = None) -> None:
        if content_type.startswith("text/html") and status == 200 and not (headers or {}).get("Content-Security-Policy"):
            payload = embed_module_html(payload, self.path)
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
        if content_type.startswith('text/html') and 'Content-Security-Policy' not in (headers or {}):
            csp = page_csp(payload)
            self.send_header('Content-Security-Policy', csp)
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(payload)

    def _json(self, status: int, value: dict) -> None:
        self._send(status, json.dumps(value, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _error(self, status: int, message: str) -> None:
        if self.path == "/api/upload":
            upload_progress.update(self.headers.get("X-Upload-Id"), "error")
        self._json(status, {"error": message})

    def do_GET(self) -> None:
        if not self._trusted_request():
            return
        try:
            parsed = urlparse(self.path)
            if parsed.path == '/api/auth/status':
                self._auth_status()
                return
            if parsed.path == '/api/health':
                self._json(200, {"ok": True, "storage": "sqlite", "sectionPermissions": True, "sourceRevision": RUNTIME_SOURCE_REVISION})
                return
            embedded_root = parsed.path in {'/', '/index.html'} and parse_qs(parsed.query).get('next') == ['1']
            if embedded_root and not self._authorize('GET', '/rights-workspace'):
                return
            if serve_next(self, parsed.path):
                return
            if parsed.path == '/favicon.ico':
                self._send(302, b'', 'text/plain', {'Location': '/next/platform-icon.svg'})
                return
            assets = {
                '/icons.svg': 'image/svg+xml; charset=utf-8',
                '/theme.css': 'text/css; charset=utf-8',
                '/ui-tokens.css': 'text/css; charset=utf-8',
                '/finance-center.css': 'text/css; charset=utf-8',
                '/finance-center.js': 'text/javascript; charset=utf-8',
                '/settlement.css': 'text/css; charset=utf-8',
                '/dashboard.js': 'text/javascript; charset=utf-8',
                '/dashboard.css': 'text/css; charset=utf-8',
                '/settlement-hooks.js': 'text/javascript; charset=utf-8',
                '/settlement-core.js': 'text/javascript; charset=utf-8',
                '/settlement-start.js': 'text/javascript; charset=utf-8',
                '/settlement-views.js': 'text/javascript; charset=utf-8',
                '/download.js': 'text/javascript; charset=utf-8',
                '/configuration.js': 'text/javascript; charset=utf-8',
                '/configuration.css': 'text/css; charset=utf-8',
                '/workspace.js': 'text/javascript; charset=utf-8',
                '/workspace.css': 'text/css; charset=utf-8',
                '/penalties.js': 'text/javascript; charset=utf-8',
                '/settlement-penalty-hooks.js': 'text/javascript; charset=utf-8',
                '/settlement-preview.js': 'text/javascript; charset=utf-8',
                '/table-a11y.js': 'text/javascript; charset=utf-8',
            }
            if parsed.path in assets:
                self._send(200, (WEB_ROOT / parsed.path[1:]).read_bytes(), assets[parsed.path])
                return
            if not self._authorize('GET', parsed.path):
                return
            if parsed.path == '/api/auth/accounts':
                self._json(200, {'accounts': account_store.list_accounts()})
                return
            if http_routes.handle_settlement_get(self, parsed):
                return
            if http_routes.handle_data_get(self, parsed):
                return
            self._error(404, "页面不存在")
        except ValueError as exc:
            self._error(400, str(exc))
        except Exception as exc:
            self._error(500, str(exc))

    def do_DELETE(self) -> None:
        if not self._trusted_request(write=True):
            return
        try:
            parsed = urlparse(self.path)
            if not self._authorize("DELETE", parsed.path):
                return
            if parsed.path != "/api/dataset":
                self._error(404, "页面不存在")
                return
            dataset_id = parse_qs(parsed.query).get("id", [""])[0]
            if not dataset_id:
                self._error(400, "缺少要删除的数据编号")
                return
            existing = get_dataset(dataset_id)
            if existing is None:
                self._error(404, "找不到要删除的数据，可能已被删除")
                return
            result = delete_datasets([dataset_id])
            self._json(200, {"deleted": {"datasetId": dataset_id}, **result})
        except Exception as exc:
            self._error(500, str(exc))

    def do_POST(self) -> None:
        if not self._trusted_request(write=True):
            return
        if self.path not in PUBLIC_WRITES and not self._authorize("POST", self.path):
            return
        uploading = self.path == "/api/upload"
        if uploading and not UPLOAD_SLOT.acquire(blocking=False):
            self.close_connection = True
            self._error(429, "已有文件正在导入，请完成后再上传")
            return
        try:
            self._handle_post()
        finally:
            if uploading:
                UPLOAD_SLOT.release()

    def _handle_post(self) -> None:
        try:
            content_length = int(self.headers.get("Content-Length", "0"))
            if content_length <= 0:
                self._error(400, "请求内容为空")
                return
            limit = (20 * 1024 * 1024 if self.path == '/api/settlement/voucher' else
                     MAX_UPLOAD_BYTES if self.path == "/api/upload" else
                     4096 if self.path.startswith("/api/auth/") else 1024 * 1024)
            if content_length > limit:
                self.close_connection = True
                self._error(413, '凭证超过20MB限制' if self.path == '/api/settlement/voucher' else
                            "文件超过 100MB 限制" if self.path == "/api/upload" else "请求内容超过 1MB 限制")
                return
            payload = self.rfile.read(content_length)
            if http_routes.handle_settlement_post(self, payload, content_length):
                return
            if self.path == "/api/datasets/delete":
                request = json.loads(payload)
                ids = request.get("datasetIds")
                if not isinstance(ids, list):
                    raise ValueError("缺少文件列表")
                self._json(200, delete_datasets(ids))
                return
            if self.path == "/api/deletion-backups/restore":
                request = json.loads(payload)
                restore_deletion_backup(request.get("backupId", ""))
                self._json(200, {"restored": True})
                return
            if self.path == "/api/manual-entry":
                request = json.loads(payload.decode("utf-8"))
                business_type, record = _manual_entry_record(request)
                labels = {
                    "rights_product": "权益产品",
                    "rights_retention": "权益产品留存",
                    "micro_topup": "小额话费",
                    "qinghai_topup": "青海话费",
                    "manager_topup": "客户经理话费",
                }
                dataset_id = uuid.uuid4().hex
                filename = f"手动录入-{labels[business_type]}-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
                records = [record]
                schema = infer_schema(records)
                schema.update({"businessType": business_type, "entryMode": "manual"})
                mapping = infer_business_mapping(records, business_type)
                if mapping is None:
                    raise ValueError("手动录入字段不完整，请检查后重试")
                schema["mapping"] = mapping
                schema["mappingVersion"] = MAPPING_VERSION
                dataset = {"fileName": filename, "records": records, "schema": schema}
                upload_progress.update(self.headers.get("X-Upload-Id"), "saving")
                save_dataset(dataset_id, filename, records, schema)
                response = _dataset_response(dataset_id, dataset)
                upload_progress.update(self.headers.get("X-Upload-Id"), "done")
                self._json(200, response)
                threading.Thread(target=dashboards.prewarm,
                                 kwargs={'business_types': _prewarm_targets(response.get('businessType')),
                                         'reason': '上传完成'}, daemon=True).start()
                return
            if self.path == "/api/upload":
                filename = unquote(self.headers.get("X-Filename", "upload.csv"))
                content_hash = hashlib.sha256(payload).hexdigest()
                duplicate = find_dataset_by_hash(content_hash=content_hash)
                if duplicate:
                    self._json(409, {"error": "文件已存在，请勿重复上传：" + duplicate["fileName"], "duplicate": duplicate})
                    return
                upload_progress.update(self.headers.get("X-Upload-Id"), "reading")
                records = read_table(payload, filename)
                upload_progress.update(self.headers.get("X-Upload-Id"), "checking")
                record_hash = _records_content_hash(records)
                duplicate = find_dataset_by_hash(record_hash=record_hash)
                if duplicate:
                    self._json(409, {"error": "数据内容已存在，请勿重复上传：" + duplicate["fileName"], "duplicate": duplicate})
                    return
                for item in (item for item in list_datasets(limit=None) if not item.get("recordHash")):
                    stored = get_dataset(item["datasetId"])
                    existing_hash = _records_content_hash(stored.get("records", [])) if stored else ""
                    if existing_hash == record_hash:
                        self._json(409, {"error": "数据内容已存在，请勿重复上传：" + item["fileName"], "duplicate": item})
                        return
                    if existing_hash:
                        try:
                            update_dataset_hashes(item["datasetId"], record_hash=existing_hash)
                        except ValueError:
                            pass
                requested_type = self.headers.get("X-Business-Type", "auto").strip() or "auto"
                if requested_type == "auto":
                    business_type, mapping = _detect_upload_business_type(records, filename)
                    classification_mode = "auto"
                else:
                    if requested_type not in UPLOAD_BUSINESS_TYPES:
                        raise ValueError("未知的导入业务分类")
                    business_type = requested_type
                    preferred = "micro_topup" if business_type == MIXED_TOPUP_TYPE else business_type
                    mapping = infer_business_mapping(records, preferred)
                    if mapping is None:
                        raise ValueError("所选业务分类与数据表头不匹配，请检查分类或表头")
                    classification_mode = "manual"
                dataset_id = uuid.uuid4().hex
                schema = infer_schema(records)
                if business_type == "rights_product" and not mapping["fields"].get("distributor"):
                    raise ValueError("权益产品数据缺少分销商字段，无法生成分销商办理统计")
                schema["businessType"] = business_type
                schema["classificationMode"] = classification_mode
                if business_type in {'rights_product', 'rights_retention'} and self.headers.get('X-Retention-Month'):
                    schema['retentionMonth'] = settlement.valid_month(self.headers['X-Retention-Month'])
                import_mode = self.headers.get('X-Rights-Import-Mode', 'normal')
                if import_mode not in {'normal', 'supplement_other'}:
                    raise ValueError('未知的权益导入方式')
                if import_mode == 'supplement_other':
                    from dashboards import validate_rights_supplement
                    validate_rights_supplement(records, mapping)
                    schema['rightsImportMode'] = import_mode
                schema["mapping"] = mapping
                schema["mappingVersion"] = MAPPING_VERSION
                if business_type == "rights_refund":
                    schema["sourceProvince"] = "山西"
                    schema["productAliases"] = product_names()
                suffix = Path(filename).suffix.lower() or ".data"
                schema["contentHash"] = content_hash
                schema["recordHash"] = record_hash
                schema["fileSize"] = len(payload)
                schema["storageName"] = f"{business_type}_{datetime.now().strftime('%Y%m%d%H%M%S')}_{uuid.uuid4().hex[:8]}{suffix}"
                dataset = {"fileName": filename, "records": records, "schema": schema}
                if business_type == 'rights_product':
                    observations = _embedded_rights_retention(dataset, mapping, strict=False)
                    if observations:
                        schema['retentionImportIssues'] = observations['schema']['retentionImportIssues']
                save_dataset(dataset_id, filename, records, schema)
                from dashboards import preprocess_upload
                try:
                    preparation = preprocess_upload(get_dataset(dataset_id))
                except Exception as exc:
                    preparation = {'status':'pending','message':'原始文件已保存，标准化缓存将在读取统计时重新生成'}
                self._json(200, {**_dataset_response(dataset_id, dataset), 'calculationPreparation':preparation})
                return
            self._error(404, "接口不存在")
        except (ValueError, json.JSONDecodeError) as exc:
            self._error(400, str(exc))
        except Exception as exc:
            self._error(500, str(exc))


def _prewarm_targets(business_type):
    """上传后只预热会被这次数据影响的看板。"""
    kind = str(business_type or '')
    if kind.startswith('rights'):
        return ('rights_product',)
    if kind in {'micro_topup', 'qinghai_topup', 'manager_topup'}:
        return (kind,)
    return dashboards.PREWARM_TYPES

def _browser_dashboard(dashboard):
    """浏览器只需要看板展示数据；rightsSettlementRows 达数 MB，仅服务端导出与利润页使用。"""
    if not isinstance(dashboard, dict) or 'rightsSettlementRows' not in dashboard:
        return dashboard
    return {key: value for key, value in dashboard.items() if key != 'rightsSettlementRows'}

