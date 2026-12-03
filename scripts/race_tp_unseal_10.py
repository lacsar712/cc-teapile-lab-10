#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""race_tp_unseal_10 · BL-勐海01 封后回改草稿 · 双会话同刻争用脚本。

题目要求：两名联读员（两个登录会话/两枚令牌）在两端对同一条已封存
BL-勐海01 同时点「回改草稿」，验证 f10 形态一闸口（渥堆切流账册 +
pile_gate 联读锁 + blend_svc 事务写口）下：

  * 两个请求都失败（HTTP 409 / code=SEALED_REVERT_DENIED / 拒因挂
    seal_state_bar 封存态条）；
  * 回改草稿不落行：BL-勐海01 仍只有 1 行且状态「已封存」，无草稿行；
  * 账册 deny_count 恰好 +2（每次拒绝都拒回刷留痕）；
  * store_svc 干仓旁灯仍把该链点红，可回改集合不含 BL-勐海01。

用法：
  python3 scripts/race_tp_unseal_10.py                 # 自启服务（临时库）跑完即停
  python3 scripts/race_tp_unseal_10.py --port 13509
  python3 scripts/race_tp_unseal_10.py --base-url http://127.0.0.1:13509   # 打已在跑的服务
脚本客户端仅用标准库；自启服务优先使用 /workspace/.venv/bin/python（含 bottle/waitress）。
"""
from __future__ import annotations

import argparse
import json
import os
import subprocess
import sys
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
BACKEND = ROOT / "backend"
FRONTEND = ROOT / "frontend"
BLEND_NO = "BL-勐海01"
PILE_NO = "PILE-勐海01"


class Client:
    def __init__(self, base_url: str, token: str | None = None):
        self.base = base_url.rstrip("/")
        self.token = token

    def call(self, method: str, path: str, body: dict | None = None, token: str | None = None):
        url = self.base + path
        data = json.dumps(body or {}).encode("utf-8") if body is not None else None
        headers = {"Content-Type": "application/json"} if data is not None else {}
        tk = token if token is not None else self.token
        if tk:
            headers["X-Teapile-Token"] = tk
        req = urllib.request.Request(url, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                raw = resp.read().decode("utf-8")
                return resp.status, json.loads(raw or "{}")
        except urllib.error.HTTPError as e:
            raw = e.read().decode("utf-8", errors="replace")
            try:
                payload = json.loads(raw or "{}")
            except json.JSONDecodeError:
                payload = {"raw": raw}
            return e.code, payload

    def login(self, username: str, password: str = "teapile") -> str:
        st, data = self.call("POST", "/api/login", {"username": username, "password": password})
        if st != 200 or not data.get("token"):
            raise RuntimeError(f"登录失败 {username}: HTTP {st} {data}")
        self.token = data["token"]
        return self.token


def wait_ready(base_url: str, timeout: float = 40.0) -> None:
    deadline = time.time() + timeout
    last = None
    while time.time() < deadline:
        try:
            with urllib.request.urlopen(base_url + "/login", timeout=3) as r:
                if r.status == 200:
                    return
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(0.5)
    raise RuntimeError(f"服务未就绪 {base_url}: {last}")


def probe(base_url: str, timeout: float = 2.0) -> bool:
    """端口上是否已有可对接的 teapile 服务（/login 200）。"""
    try:
        with urllib.request.urlopen(base_url + "/login", timeout=timeout) as r:
            return r.status == 200
    except Exception:  # noqa: BLE001
        return False


def spawn_server(port: int, python_bin: str | None, data_dir: Path) -> subprocess.Popen:
    py = python_bin or (str(ROOT / ".venv" / "bin" / "python")
                        if (ROOT / ".venv" / "bin" / "python").exists() else sys.executable)
    env = dict(os.environ)
    env.update({
        "TEAPILE_DATA": str(data_dir),
        "TEAPILE_PORT": str(port),
        "TEAPILE_FRONTEND": str(FRONTEND),
        "PYTHONPATH": str(BACKEND) + (os.pathsep + env.get("PYTHONPATH", "") if env.get("PYTHONPATH") else ""),
    })
    proc = subprocess.Popen(
        [py, "-m", "main"], cwd=str(BACKEND), env=env,
        stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True,
    )
    return proc


def stop_server(proc: subprocess.Popen | None) -> None:
    if not proc:
        return
    proc.terminate()
    try:
        proc.wait(timeout=10)
    except subprocess.TimeoutExpired:
        proc.kill()


def find_blend_id(cli: Client) -> int:
    st, data = cli.call("GET", "/api/blends", token=cli.token)
    assert st == 200, (st, data)
    for r in data.get("items", []):
        if r.get("blend_no") == BLEND_NO:
            return int(r["id"])
    raise AssertionError(f"拼配列表缺少 {BLEND_NO}: {data}")


def ledger_deny_count(cli: Client) -> int | None:
    st, data = cli.call("GET", "/api/gate/ledger", token=cli.token)
    assert st == 200, (st, data)
    for l in data.get("items", []):
        if l.get("blend_no") == BLEND_NO:
            return int(l.get("deny_count") or 0)
    return None


def run_race(base_url: str) -> tuple[bool, list[str]]:
    report: list[str] = []
    ok = True

    def check(name: str, cond: bool, detail: str = ""):
        nonlocal ok
        ok = ok and cond
        report.append(f"[{'PASS' if cond else 'FAIL'}] {name}" + (f" — {detail}" if detail else ""))

    admin = Client(base_url)
    token_a = admin.login("dispatcher")   # 联读席 A 会话
    token_b = admin.login("dispatcher")   # 联读席 B 会话（另一枚令牌/双会话）
    check("双会话登录（两枚独立令牌）", token_a != token_b, f"tokenA={token_a[:8]}… tokenB={token_b[:8]}…")
    cli_a, cli_b = Client(base_url, token_a), Client(base_url, token_b)

    blend_id = find_blend_id(admin)
    before_rows = None
    st, blends = admin.call("GET", "/api/blends")
    before_key_rows = [r for r in blends.get("items", []) if r.get("blend_no") == BLEND_NO]
    before_total = len(blends.get("items", []))
    before_deny = ledger_deny_count(admin) or 0
    report.append(f"[INFO] {BLEND_NO} id={blend_id} 争用前同号行数={len(before_key_rows)} "
                  f"状态={before_key_rows[0].get('status') if before_key_rows else '?'} "
                  f"拼配总行={before_total} 账册拒次={before_deny}")

    # 屏障齐发：两个联读员同刻回改
    barrier = threading.Barrier(2)
    outcomes: dict[str, tuple] = {}

    def hit(tag: str, cli: Client):
        barrier.wait()
        outcomes[tag] = cli.call("POST", f"/api/blends/{blend_id}/revert-draft", body={})

    t_a = threading.Thread(target=hit, args=("A", cli_a), name="race-session-A")
    t_b = threading.Thread(target=hit, args=("B", cli_b), name="race-session-B")
    t_a.start(); t_b.start(); t_a.join(30); t_b.join(30)
    check("两个竞速线程均结束", not t_a.is_alive() and not t_b.is_alive())

    for tag in ("A", "B"):
        st, body = outcomes.get(tag, (None, {}))
        deny = (body or {}).get("deny") or {}
        cond = (st == 409 and body.get("code") == "SEALED_REVERT_DENIED"
                and deny.get("hang") == "seal_state_bar"
                and deny.get("status") == "已封存")
        check(f"会话{tag} 回改被联读锁拒绝（409/拒因挂封存态条）", cond,
              f"http={st} code={body.get('code')} reason={body.get('error')}")

    # 争用后账实核对
    st, blends = admin.call("GET", "/api/blends")
    key_rows = [r for r in blends.get("items", []) if r.get("blend_no") == BLEND_NO]
    check("回改草稿不落行：BL-勐海01 同号仍仅 1 行", len(key_rows) == 1, f"同号行数={len(key_rows)}")
    check("拼配表总行数未抬升", len(blends.get("items", [])) == before_total,
          f"before={before_total} after={len(blends.get('items', []))}")
    check("状态仍已封存（拼配表）", len(key_rows) == 1 and key_rows[0].get("status") == "已封存",
          f"status={key_rows[0].get('status') if key_rows else None}")
    draft_rows = [r for r in key_rows if r.get("status") == "草稿拼配"]
    check("BL-勐海01 名下无草稿行（未叠双行草稿）", len(draft_rows) == 0)

    after_deny = ledger_deny_count(admin)
    check("账册拒回计数恰好 +2（双请求各留痕）", after_deny == before_deny + 2,
          f"before={before_deny} after={after_deny}")

    st, lamp = admin.call("GET", "/api/drystores/lamp")
    lamp_item = next((i for i in lamp.get("items", []) if i.get("pile_no") == PILE_NO), None)
    check("store_svc 干仓旁灯对 BL-勐海01 亮红（非可回草稿绿）",
          st == 200 and lamp_item and lamp_item.get("lamp") == "red"
          and lamp_item.get("revertable") is False,
          f"lamp={lamp_item.get('lamp') if lamp_item else None}")

    st, rev = admin.call("GET", "/api/blends/revertable")
    check("可回改集合已排除 BL-勐海01", st == 200 and BLEND_NO not in rev.get("keys", []),
          f"keys={rev.get('keys')}")

    st, detail = admin.call("GET", f"/api/blends/{blend_id}/detail")
    check("封存详情对读仍为已封存且裁决拒绝",
          st == 200 and detail.get("item", {}).get("status") == "已封存"
          and detail.get("verdict", {}).get("allowed") is False,
          f"detail_status={detail.get('item', {}).get('status')}")

    return ok, report


def main() -> int:
    ap = argparse.ArgumentParser(description="race_tp_unseal_10 双会话封后回改争用脚本")
    ap.add_argument("--base-url", default=None, help="已在运行的服务地址；不给定则自启 waitress")
    ap.add_argument("--port", type=int, default=13509)
    ap.add_argument("--python", default=None, help="自启服务用的 Python 解释器")
    ap.add_argument("--data-dir", default=None, help="自启服务的数据目录（默认临时目录）")
    ap.add_argument("--keep-server", action="store_true", help="自启服务跑完不停止（调试用）")
    args = ap.parse_args()

    proc = None
    if args.base_url:
        base_url = args.base_url.rstrip("/")
        print(f"[race_tp_unseal_10] 对接已有服务 {base_url}")
    else:
        base_url = f"http://127.0.0.1:{args.port}"
        if probe(base_url):
            print(f"[race_tp_unseal_10] {base_url} 已有服务在跑，直接对接（不自启、不清理对方进程）")
        else:
            data_dir = Path(args.data_dir) if args.data_dir else Path(tempfile.mkdtemp(prefix="race_tp_unseal_10_"))
            data_dir.mkdir(parents=True, exist_ok=True)
            print(f"[race_tp_unseal_10] 自启服务 {base_url} 数据目录={data_dir}")
            proc = spawn_server(args.port, args.python, data_dir)
            try:
                wait_ready(base_url)
            except Exception as e:  # noqa: BLE001
                print(e)
                if proc.stdout:
                    print(proc.stdout.read()[-4000:])
                stop_server(proc)
                return 2

    try:
        ok, report = run_race(base_url)
    finally:
        if proc and not args.keep_server:
            stop_server(proc)
        elif proc and args.keep_server:
            print(f"[race_tp_unseal_10] 保留服务进程 pid={proc.pid}")

    print("\n===== race_tp_unseal_10 双会话争用报告（BL-勐海01）=====")
    for line in report:
        print(line)
    print("=" * 56)
    print("结论：", "全部通过 —— 封后回改双请求均被联读锁拒绝，账实一致" if ok
          else "存在失败项 —— 封后回改闸口未生效")
    return 0 if ok else 1


if __name__ == "__main__":
    raise SystemExit(main())
