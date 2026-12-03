# -*- coding: utf-8 -*-
from __future__ import annotations
from bottle import request
from auth import user_of


def current_user():
    token = request.get_cookie("teapile_session") or request.headers.get("X-Teapile-Token")
    return user_of(token)


def require_login():
    u = current_user()
    if not u:
        from bottle import HTTPError
        raise HTTPError(401, "未登录")
    return u


def require_write():
    u = require_login()
    if u.get("role") != "dispatcher":
        from bottle import HTTPError
        raise HTTPError(403, "只读账号不能写库")
    return u
