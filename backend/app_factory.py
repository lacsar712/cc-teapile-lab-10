# -*- coding: utf-8 -*-
from __future__ import annotations
import os
from pathlib import Path
from bottle import Bottle, request, response, static_file, redirect, FormsDict
from urllib.parse import parse_qsl
from auth import ensure_users, login
from session_util import current_user, require_login, require_write
from seed import seed_data
from services import pile_gate
from services.policy import policy_bundle

FRONTEND = Path(os.environ.get("TEAPILE_FRONTEND") or str(Path(__file__).resolve().parents[1] / "frontend"))
PAGE_SLUGS = ['leaves', 'piles', 'turns', 'climates', 'moistures', 'judges', 'drystores', 'blends']


def create_app() -> Bottle:
    ensure_users()
    seed_data()
    # f10 形态一：启动即把既有『已封存』键补登渥堆切流账册（联读锁）。
    pile_gate.backfill_seal_ledger()
    app = Bottle()

    @app.hook("before_request")
    def _normalize_utf8_query():
        # Bottle 0.13 对查询串百分号解码固定用 latin-1，而本仓批号/拼配号含中文
        # （如 PILE-勐海01），浏览器 encodeURIComponent 发的是 UTF-8 字节。
        # 这里按 UTF-8 重解并预置 request.query 缓存，保证联读快照能命中中文键。
        qs = request.environ.get("QUERY_STRING", "")
        if not qs:
            return
        qd = FormsDict()
        for k, v in parse_qsl(qs, keep_blank_values=True, encoding="utf-8"):
            qd[k] = v
        request.environ["bottle.request.query"] = qd

    @app.get("/login")
    def login_page():
        return static_file("login.html", root=str(FRONTEND))

    @app.post("/api/login")
    def api_login():
        body = request.json or {}
        token = login(str(body.get("username") or ""), str(body.get("password") or ""))
        if not token:
            response.status = 401
            return {"error": "用户名或密码错误"}
        response.set_cookie("teapile_session", token, path="/", httponly=True)
        from auth import user_of
        return {"ok": True, "user": user_of(token), "token": token}

    @app.post("/api/logout")
    def api_logout():
        response.delete_cookie("teapile_session", path="/")
        return {"ok": True}

    @app.get("/api/me")
    def api_me():
        return {"user": require_login()}

    @app.get("/api/policy")
    def api_policy():
        require_login()
        return policy_bundle()

    @app.get("/api/gate/snapshot")
    def api_snapshot():
        require_login()
        return pile_gate.snapshot(request.query.get("pile_no") or "")

    @app.get("/api/gate/triage")
    def api_triage():
        require_login()
        return pile_gate.triage()

    @app.get("/api/gate/board")
    def api_board():
        require_login()
        return pile_gate.board()

    @app.get("/api/gate/ledger")
    def api_gate_ledger():
        require_login()
        return pile_gate.ledger_board()

    @app.get("/api/gate/reconcile")
    def api_gate_reconcile():
        require_login()
        return pile_gate.reconcile_lamps()


    @app.get("/api/leaves")
    def api_list_leaves():
        require_login()
        from services import leaf_svc as svc
        return {"items": svc.list_items()}

    @app.get("/api/leaves/summary")
    def api_sum_leaves():
        require_login()
        from services import leaf_svc as svc
        return svc.summarize()

    @app.post("/api/leaves")
    def api_create_leaves():
        u = require_write()
        from services import leaf_svc as svc
        body = request.json or {}
        try:
            item = svc.create_item(body, u["username"])
        except ValueError as e:
            response.status = 400
            return {"error": str(e)}
        return {"item": item}

    @app.post("/api/leaves/<item_id:int>/status")
    def api_status_leaves(item_id):
        u = require_write()
        from services import leaf_svc as svc
        body = request.json or {}
        try:
            item = svc.update_status(item_id, str(body.get("status") or ""), u["username"])
        except ValueError as e:
            response.status = 400
            return {"error": str(e)}
        return {"item": item}

    @app.get("/api/piles")
    def api_list_piles():
        require_login()
        from services import pile_svc as svc
        return {"items": svc.list_items()}

    @app.get("/api/piles/summary")
    def api_sum_piles():
        require_login()
        from services import pile_svc as svc
        return svc.summarize()

    @app.post("/api/piles")
    def api_create_piles():
        u = require_write()
        from services import pile_svc as svc
        body = request.json or {}
        try:
            item = svc.create_item(body, u["username"])
        except ValueError as e:
            response.status = 400
            return {"error": str(e)}
        return {"item": item}

    @app.post("/api/piles/<item_id:int>/status")
    def api_status_piles(item_id):
        u = require_write()
        from services import pile_svc as svc
        body = request.json or {}
        try:
            item = svc.update_status(item_id, str(body.get("status") or ""), u["username"])
        except ValueError as e:
            response.status = 400
            return {"error": str(e)}
        return {"item": item}

    @app.get("/api/turns")
    def api_list_turns():
        require_login()
        from services import turn_svc as svc
        return {"items": svc.list_items()}

    @app.get("/api/turns/summary")
    def api_sum_turns():
        require_login()
        from services import turn_svc as svc
        return svc.summarize()

    @app.post("/api/turns")
    def api_create_turns():
        u = require_write()
        from services import turn_svc as svc
        body = request.json or {}
        try:
            item = svc.create_item(body, u["username"])
        except ValueError as e:
            response.status = 400
            return {"error": str(e)}
        return {"item": item}

    @app.post("/api/turns/<item_id:int>/status")
    def api_status_turns(item_id):
        u = require_write()
        from services import turn_svc as svc
        body = request.json or {}
        try:
            item = svc.update_status(item_id, str(body.get("status") or ""), u["username"])
        except ValueError as e:
            response.status = 400
            return {"error": str(e)}
        return {"item": item}

    @app.get("/api/climates")
    def api_list_climates():
        require_login()
        from services import climate_svc as svc
        return {"items": svc.list_items()}

    @app.get("/api/climates/summary")
    def api_sum_climates():
        require_login()
        from services import climate_svc as svc
        return svc.summarize()

    @app.post("/api/climates")
    def api_create_climates():
        u = require_write()
        from services import climate_svc as svc
        body = request.json or {}
        try:
            item = svc.create_item(body, u["username"])
        except ValueError as e:
            response.status = 400
            return {"error": str(e)}
        return {"item": item}

    @app.post("/api/climates/<item_id:int>/status")
    def api_status_climates(item_id):
        u = require_write()
        from services import climate_svc as svc
        body = request.json or {}
        try:
            item = svc.update_status(item_id, str(body.get("status") or ""), u["username"])
        except ValueError as e:
            response.status = 400
            return {"error": str(e)}
        return {"item": item}

    @app.get("/api/moistures")
    def api_list_moistures():
        require_login()
        from services import moisture_svc as svc
        return {"items": svc.list_items()}

    @app.get("/api/moistures/summary")
    def api_sum_moistures():
        require_login()
        from services import moisture_svc as svc
        return svc.summarize()

    @app.post("/api/moistures")
    def api_create_moistures():
        u = require_write()
        from services import moisture_svc as svc
        body = request.json or {}
        try:
            item = svc.create_item(body, u["username"])
        except ValueError as e:
            response.status = 400
            return {"error": str(e)}
        return {"item": item}

    @app.post("/api/moistures/<item_id:int>/status")
    def api_status_moistures(item_id):
        u = require_write()
        from services import moisture_svc as svc
        body = request.json or {}
        try:
            item = svc.update_status(item_id, str(body.get("status") or ""), u["username"])
        except ValueError as e:
            response.status = 400
            return {"error": str(e)}
        return {"item": item}

    @app.get("/api/judges")
    def api_list_judges():
        require_login()
        from services import judge_svc as svc
        return {"items": svc.list_items()}

    @app.get("/api/judges/summary")
    def api_sum_judges():
        require_login()
        from services import judge_svc as svc
        return svc.summarize()

    @app.post("/api/judges")
    def api_create_judges():
        u = require_write()
        from services import judge_svc as svc
        body = request.json or {}
        try:
            item = svc.create_item(body, u["username"])
        except ValueError as e:
            response.status = 400
            return {"error": str(e)}
        return {"item": item}

    @app.post("/api/judges/<item_id:int>/status")
    def api_status_judges(item_id):
        u = require_write()
        from services import judge_svc as svc
        body = request.json or {}
        try:
            item = svc.update_status(item_id, str(body.get("status") or ""), u["username"])
        except ValueError as e:
            response.status = 400
            return {"error": str(e)}
        return {"item": item}

    @app.get("/api/drystores")
    def api_list_drystores():
        require_login()
        from services import store_svc as svc
        return {"items": svc.list_items()}

    @app.get("/api/drystores/summary")
    def api_sum_drystores():
        require_login()
        from services import store_svc as svc
        return svc.summarize()

    @app.get("/api/drystores/lamp")
    def api_drystores_lamp():
        require_login()
        from services import store_svc as svc
        return svc.dry_side_lamp()

    @app.post("/api/drystores")
    def api_create_drystores():
        u = require_write()
        from services import store_svc as svc
        body = request.json or {}
        try:
            item = svc.create_item(body, u["username"])
        except ValueError as e:
            response.status = 400
            return {"error": str(e)}
        return {"item": item}

    @app.post("/api/drystores/<item_id:int>/status")
    def api_status_drystores(item_id):
        u = require_write()
        from services import store_svc as svc
        body = request.json or {}
        try:
            item = svc.update_status(item_id, str(body.get("status") or ""), u["username"])
        except ValueError as e:
            response.status = 400
            return {"error": str(e)}
        return {"item": item}

    @app.get("/api/blends")
    def api_list_blends():
        require_login()
        from services import blend_svc as svc
        return {"items": svc.list_items()}

    @app.get("/api/blends/summary")
    def api_sum_blends():
        require_login()
        from services import blend_svc as svc
        return svc.summarize()

    @app.get("/api/blends/revertable")
    def api_blends_revertable():
        require_login()
        from services import blend_svc as svc
        return svc.revertable_list()

    @app.get("/api/blends/reads")
    def api_blends_reads():
        require_login()
        from services import blend_svc as svc
        return svc.read_board()

    @app.get("/api/blends/<item_id:int>/detail")
    def api_blend_detail(item_id):
        require_login()
        from services import blend_svc as svc
        detail = svc.seal_detail(item_id)
        if not detail:
            response.status = 404
            return {"error": "拼配记录不存在"}
        return detail

    @app.post("/api/blends")
    def api_create_blends():
        u = require_write()
        from services import blend_svc as svc
        body = request.json or {}
        try:
            item = svc.create_item(body, u["username"])
        except ValueError as e:
            response.status = 400
            return {"error": str(e)}
        return {"item": item}

    @app.post("/api/blends/<item_id:int>/status")
    def api_status_blends(item_id):
        u = require_write()
        from services import blend_svc as svc
        body = request.json or {}
        try:
            item = svc.update_status(item_id, str(body.get("status") or ""), u["username"])
        except pile_gate.SealedRevertDenied as e:
            response.status = 409
            return {"error": str(e), "code": e.code, "deny": e.deny_payload()}
        except ValueError as e:
            response.status = 400
            return {"error": str(e)}
        return {"item": item}

    @app.post("/api/blends/<item_id:int>/revert-draft")
    def api_blend_revert_draft(item_id):
        u = require_write()
        from services import blend_svc as svc
        try:
            item = svc.revert_to_draft(item_id, u["username"])
        except pile_gate.SealedRevertDenied as e:
            # 拒因结构化挂在封存态条（deny.hang=seal_state_bar）
            response.status = 409
            return {"error": str(e), "code": e.code, "deny": e.deny_payload()}
        except ValueError as e:
            response.status = 400
            return {"error": str(e)}
        return {"ok": True, "item": item}


    @app.get("/static/<filepath:path>")
    def static_files(filepath):
        return static_file(filepath, root=str(FRONTEND))

    @app.get("/")
    def home():
        if not current_user():
            return redirect("/login")
        return redirect("/leaves.html")

    def _bind_page(slug: str):
        @app.get(f"/{slug}.html")
        def _page(slug=slug):
            if not current_user():
                return redirect("/login")
            return static_file(f"{slug}.html", root=str(FRONTEND))
        return _page

    for s in PAGE_SLUGS:
        _bind_page(s)

    return app
