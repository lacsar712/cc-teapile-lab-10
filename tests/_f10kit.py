# -*- coding: utf-8 -*-
"""teapile-f10（BK_a/BK_b/BK_c）公共夹具。

每个用例拿到一份独立临时 SQLite（含 BL-勐海01 全链种子 + 账册回填），
并可按需启动一个真 WSGI 服务（多线程）做双会话 HTTP 争用验证。

注意：db.DB_PATH / db.DATA 在调用前被显式改写到临时目录，
因此本套件不依赖环境变量、也不污染 /workspace/.testdata2。
"""
from __future__ import annotations

import json
import sys
import threading
import urllib.error
import urllib.parse
import urllib.request
from http.server import ThreadingHTTPServer
from pathlib import Path
from wsgiref.simple_server import WSGIRequestHandler, WSGIServer

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
TESTS_DIR = Path(__file__).resolve().parent
for _p in (str(BACKEND), str(TESTS_DIR)):
    if _p not in sys.path:
        sys.path.insert(0, _p)

import db  # noqa: E402
from seed import seed_data  # noqa: E402
from services import pile_gate  # noqa: E402


CHAIN = {
    "blend_no": "BL-勐海01",
    "pile_no": "PILE-勐海01",
    "judge_no": "JG-01",
    "store_no": "DS-01",
    "intake_no": "IN-勐海-01",
}


class FreshTeaDB:
    """临时库 + 标准种子 + 封后账册回填。"""

    def __init__(self, tmp_path: Path):
        self.dir = Path(tmp_path) / "teapile_f10"
        self.dir.mkdir(parents=True, exist_ok=True)
        self.db_path = self.dir / "teapile.sqlite3"
        # db 模块在 import 时按环境变量定过路径；这里运行期改写全局，
        # connect()/audit() 每次调用都查 db 模块全局，故立即生效。
        db.DATA = self.dir
        db.DB_PATH = self.db_path
        db.ensure_db()
        seed_data()
        self.locked_seal_count = pile_gate.backfill_seal_ledger()
        self.blend01_id = self._blend_id(CHAIN["blend_no"])
        self.blend03_id = self._blend_id("BL-景迈03")

    def _blend_id(self, blend_no: str) -> int:
        with db.connect() as conn:
            row = conn.execute(
                "SELECT id FROM blend_seal WHERE blend_no=? ORDER BY id LIMIT 1",
                (blend_no,),
            ).fetchone()
        assert row is not None, f"种子缺少 {blend_no}"
        return int(row["id"])

    def count_blend_rows(self, blend_no: str | None = None, status: str | None = None) -> int:
        sql = "SELECT COUNT(*) AS c FROM blend_seal WHERE 1=1"
        args: list = []
        if blend_no is not None:
            sql += " AND blend_no=?"
            args.append(blend_no)
        if status is not None:
            sql += " AND status=?"
            args.append(status)
        with db.connect() as conn:
            return int(conn.execute(sql, args).fetchone()["c"])

    def total_blend_rows(self) -> int:
        return self.count_blend_rows()

    def get_blend(self, item_id: int) -> dict:
        from services import blend_svc

        item = blend_svc.get_item(item_id)
        assert item is not None
        return item

    def ledger(self, blend_no: str = CHAIN["blend_no"]) -> dict | None:
        return pile_gate.get_lock(blend_no)

    def insert_shadow_draft(self, blend_no: str = CHAIN["blend_no"]) -> int:
        """模拟『已封存偷回草稿』：绕过写口直接插一条同号草稿影子行。"""
        ts = db.now_iso()
        with db.connect() as conn:
            cur = conn.execute(
                "INSERT INTO blend_seal(blend_no, pile_no, judge_no, status, note, actor, "
                "created_at, updated_at) VALUES (?,?,?,?,?,?,?,?)",
                (blend_no, CHAIN["pile_no"], CHAIN["judge_no"], "草稿拼配",
                 "偷回草稿影子（fixture）", "sneak-fixture", ts, ts),
            )
            conn.commit()
            return int(cur.lastrowid)


class ThreadingWSGIServer(ThreadingHTTPServer, WSGIServer):
    daemon_threads = True
    allow_reuse_address = True


class TeaServer:
    """进程内多线程 WSGI 服务 + 极简 JSON 客户端（双会话用）。"""

    def __init__(self):
        from app_factory import create_app

        self.app = create_app()  # 内部会 ensure_users + seed_data（幂等）
        self.httpd = ThreadingWSGIServer(("127.0.0.1", 0), WSGIRequestHandler)
        self.httpd.set_app(self.app)
        self.port = int(self.httpd.server_address[1])
        self.thread = threading.Thread(target=self.httpd.serve_forever, name="f10-wsgi", daemon=True)
        self.thread.start()

    def stop(self) -> None:
        try:
            self.httpd.shutdown()
            self.httpd.server_close()
        finally:
            self.thread.join(timeout=5)

    def call(self, method: str, path: str, token: str | None = None, body: dict | None = None):
        # 路径/查询里的中文（如 PILE-勐海01）必须百分号编码，urllib 只接受 ASCII URL
        url = urllib.parse.quote(f"http://127.0.0.1:{self.port}{path}", safe=":/?&=%")
        data = json.dumps(body if body is not None else {}).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json"} if data is not None else {}
        if token:
            headers["X-Teapile-Token"] = token
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                raw = resp.read().decode("utf-8")
                return resp.status, _loads(raw), resp.headers
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", errors="replace")
            return e.code, _loads(raw), e.headers

    def login(self, username: str = "dispatcher", password: str = "teapile") -> str:
        status, data, _ = self.call("POST", "/api/login", body={"username": username, "password": password})
        assert status == 200 and data.get("token"), (status, data)
        return data["token"]

    def get(self, path: str, token: str):
        status, body, _headers = self.call("GET", path, token=token)
        return status, body

    def revert_draft(self, item_id: int, token: str):
        status, body, _headers = self.call(
            "POST", f"/api/blends/{item_id}/revert-draft", token=token, body={}
        )
        return status, body


def _loads(raw: str) -> dict:
    try:
        value = json.loads(raw or "{}")
        return value if isinstance(value, dict) else {"raw": value}
    except Exception:
        return {"raw": raw}
