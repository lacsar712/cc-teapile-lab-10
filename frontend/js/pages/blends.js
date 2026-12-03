/* 渥堆发酵仓 · 拼配封存
 * f10 闸口（形态一）：已封存键写入渥堆切流账册（pile_gate 联读锁），
 * 「回改草稿」走 /api/blends/<id>/revert-draft；被拒时拒因结构化挂在
 * 该行的封存态条（.seal-state-bar .seal-bar-deny），并由账册拒痕持久化。
 * 回改栏改读 /api/blends/revertable 可回改集合（草稿且未锁，已封存除外）。
 */
(function () {
  const api = "/api/blends";
  const title = "拼配封存";
  let role = "dispatcher";
  let ledgerMap = {};

  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]
  ));

  async function loadRole() {
    try {
      const me = await TP.get("/api/me");
      role = (me && me.user && me.user.role) || "observer";
    } catch (_) {
      role = "observer";
    }
  }

  function isSealedRow(r) {
    const lock = ledgerMap[r.blend_no];
    return r.status === "已封存" || !!(lock && lock.seal_state === "已封存锁定");
  }

  // 封存态条：状态旗 + 已封存角标（账册锁）+ 拒因槽位（拒因挂这里）
  function sealBarHtml(r) {
    const sealed = isSealedRow(r);
    const cls = sealed ? "seal-state-bar is-sealed"
      : (r.status === "草稿拼配" ? "seal-state-bar is-draft" : "seal-state-bar is-other");
    const pillCls = sealed ? "chip warn" : (r.status === "草稿拼配" ? "chip ok" : "chip");
    const badge = sealed
      ? '<span class="seal-corner-badge" title="已封存键已写入渥堆切流账册（联读锁）">已封存角标·账册锁</span>'
      : "";
    const lock = ledgerMap[r.blend_no];
    const persistedDenial = lock && lock.last_deny_reason
      ? `<div class="seal-bar-deny show" data-deny-slot="${esc(r.id)}">拒因：${esc(lock.last_deny_reason)}</div>`
      : `<div class="seal-bar-deny" data-deny-slot="${esc(r.id)}"></div>`;
    return `<div class="${cls}" data-seal-bar="${esc(r.blend_no)}" data-seal-status="${esc(r.status)}">` +
      `<span class="${pillCls}">${esc(r.status)}</span>${badge}${persistedDenial}</div>`;
  }

  function actionsHtml(r) {
    const writeDisabled = role !== "dispatcher" ? "disabled" : "";
    const revertBtn = isSealedRow(r)
      ? `<button type="button" class="btn-revert-draft" data-act="revert-draft" ` +
        `data-id="${esc(r.id)}" data-no="${esc(r.blend_no)}" ${writeDisabled}>回改草稿</button>`
      : '<span class="muted">草稿 · 可回改</span>';
    return `<div class="row-actions">${revertBtn}` +
      `<button type="button" class="secondary btn-seal-detail" data-act="detail" data-id="${esc(r.id)}">封存详情</button></div>`;
  }

  function renderTable(rows) {
    const el = document.getElementById("data-table");
    if (!el) return;
    if (!rows || !rows.length) { el.innerHTML = '<p class="muted">暂无数据</p>'; return; }
    el.innerHTML = `<table class="blend-table"><thead><tr>` +
      ["ID", "拼配号", "渥堆批号", "判定号", "封存态条", "更新时间", "操作"]
        .map((k) => `<th>${k}</th>`).join("") + `</tr></thead><tbody>` +
      rows.map((r) => `<tr data-row-id="${esc(r.id)}">` +
        `<td>${esc(r.id)}</td><td>${esc(r.blend_no)}</td><td>${esc(r.pile_no)}</td>` +
        `<td>${esc(r.judge_no)}</td><td>${sealBarHtml(r)}</td>` +
        `<td class="mono">${esc(r.updated_at || "")}</td><td>${actionsHtml(r)}</td></tr>`
      ).join("") + `</tbody></table>`;
  }

  // 回改栏：读可回改集合（已封存外），并对照展示账册锁定键
  function renderRevertSet(rev, rows) {
    const box = document.getElementById("revert-set-bar");
    if (!box) return;
    const greenChips = (rev && rev.items || []).map(
      (r) => `<span class="chip ok">${esc(r.blend_no)} · 草稿可回改</span>`
    ).join("");
    const sealedRows = (rows || []).filter((r) => r.status === "已封存");
    const redChips = sealedRows.map(
      (r) => `<span class="chip warn">${esc(r.blend_no)} · 已封存（回改集合外）</span>`
    ).join("");
    const lockedExtra = ((rev && rev.excluded_locked_keys) || [])
      .filter((k) => !sealedRows.some((r) => r.blend_no === k))
      .map((k) => `<span class="chip warn">${esc(k)} · 账册锁</span>`).join("");
    box.innerHTML =
      `<div class="revert-set-line"><b>回改栏 · 可回改集合</b>` +
      `<span class="muted">（GET /api/blends/revertable，仅草稿且账册未锁）</span></div>` +
      `<div class="chip-line">${greenChips || '<span class="muted">当前无可回改草稿</span>'}</div>` +
      `<div class="revert-set-line"><b>已封存 / 账册锁（一律不得回草稿）</b></div>` +
      `<div class="chip-line">${redChips}${lockedExtra || ""}</div>`;
  }

  function renderLedger(board) {
    const box = document.getElementById("ledger-box");
    if (!box) return;
    if (!board.items || !board.items.length) {
      box.innerHTML = '<p class="muted">账册暂无封存键（封存确认后写入）</p>';
      return;
    }
    box.innerHTML = `<p class="muted">共 ${board.count} 个已封存键；每次封后回改被拒都在此累加拒回次数与拒因</p>` +
      `<table><thead><tr><th>拼配号</th><th>锁键</th><th>锁态</th><th>拒回次数</th><th>最近拒因（挂封存态条）</th><th>最近拒时</th></tr></thead><tbody>` +
      board.items.map((l) => `<tr>` +
        `<td><b>${esc(l.blend_no)}</b></td>` +
        `<td class="mono">${esc(l.lock_key)}</td>` +
        `<td><span class="chip warn">${esc(l.seal_state)}</span></td>` +
        `<td>${esc(l.deny_count)}</td>` +
        `<td>${esc(l.last_deny_reason || "—")}</td>` +
        `<td class="mono">${esc(l.last_denied_at || "—")}</td></tr>`
      ).join("") + `</tbody></table>`;
  }

  async function showDetail(id) {
    const box = document.getElementById("seal-detail-box");
    if (!box) return;
    try {
      const d = await TP.get(`${api}/${id}/detail`);
      const it = d.item || {};
      const v = d.verdict || {};
      const snap = d.snapshot || {};
      const chain = [
        ["鲜叶入仓", snap.intake ? `${snap.intake.intake_no} · ${snap.intake.status}` : "缺"],
        ["渥堆批", snap.pile ? `${snap.pile.pile_no} · ${snap.pile.status}` : "缺"],
        ["发酵终点", snap.judge ? `${snap.judge.judge_no} · ${snap.judge.status}` : "缺"],
        ["出堆干仓", snap.store ? `${snap.store.store_no} · ${snap.store.status}` : "缺"],
        ["拼配封存", `${it.blend_no} · ${it.status}`],
      ].map(([k, val]) => `<span class="chain-pill ${String(val).includes("已封存") ? "is-sealed" : ""}">${k}：${esc(val)}</span>`).join("");
      box.innerHTML = `<div class="seal-detail ${v.allowed ? "" : "is-denied"}">` +
        `<div class="seal-detail-head"><b>封存详情 #${esc(it.id)} · ${esc(it.blend_no)}</b>` +
        `<span class="chip ${it.status === "已封存" ? "warn" : "ok"}">表状态：${esc(it.status)}</span>` +
        `<span class="chip ${v.allowed ? "ok" : "warn"}">${v.allowed ? "联读锁：可回改" : "联读锁：拒绝回改"}</span></div>` +
        `<p class="muted">裁决拒因：${esc(v.reason || "")}</p>` +
        `<div class="chain-bar">${chain}</div>` +
        `<pre class="mono seal-detail-json">${esc(JSON.stringify(d, null, 2))}</pre></div>`;
    } catch (e) {
      TP.flash(e, true);
    }
  }

  function hangDenyOnBar(blendNo, id, reason) {
    let bar = null;
    try { bar = document.querySelector(`[data-seal-bar="${CSS.escape(blendNo)}"]`); }
    catch (_) { bar = document.querySelector(`[data-seal-bar="${blendNo}"]`); }
    const slot = bar ? bar.querySelector(`[data-deny-slot="${id}"]`) : null;
    if (slot) {
      slot.textContent = "拒因：" + reason;
      slot.classList.add("show");
    }
    if (bar) bar.classList.add("denied-flash");
  }

  async function onRevert(btn) {
    const id = btn.dataset.id;
    const no = btn.dataset.no;
    btn.disabled = true;
    try {
      await TP.post(`${api}/${id}/revert-draft`, {});
      TP.flash(`${no} 已回改草稿`, false);
      await refresh();
    } catch (ex) {
      const deny = ex && ex.data && ex.data.deny;
      const reason = (deny && deny.reason) || (ex && ex.message) || String(ex);
      // 验核 2：拒因必须挂在封存态条，而不是只闪全局条
      hangDenyOnBar(no, id, reason);
      TP.flash(reason, true);
      // 账册已记拒痕，重绘后态条从账册读回持久拒因；状态仍为已封存
      await refresh();
    } finally {
      const still = document.querySelector(`button[data-act="revert-draft"][data-id="${id}"]`);
      if (still && role === "dispatcher") still.disabled = false;
    }
  }

  async function refresh() {
    const [rowsData, sum, rev, ledger] = await Promise.all([
      TP.get(api),
      TP.get(api + "/summary"),
      TP.get("/api/blends/revertable").catch(() => ({ keys: [], items: [] })),
      TP.get("/api/gate/ledger").catch(() => ({ items: [] })),
    ]);
    ledgerMap = {};
    (ledger.items || []).forEach((l) => { ledgerMap[l.blend_no] = l; });
    const rows = rowsData.items || [];
    renderTable(rows);
    const sumBox = document.getElementById("summary-box");
    if (sumBox) sumBox.textContent = JSON.stringify(sum, null, 2);
    renderRevertSet(rev, rows);
    renderLedger(ledger);
  }

  function bind() {
    TP.wireChrome();
    const refreshBtn = document.getElementById("btn-refresh");
    if (refreshBtn) refreshBtn.onclick = () => refresh().catch((e) => TP.flash(e, true));
    const form = document.getElementById("action-form");
    if (form) {
      form.onsubmit = async (e) => {
        e.preventDefault();
        try {
          const fd = new FormData(e.target);
          const body = {};
          fd.forEach((v, k) => { body[k] = v; });
          await TP.post(api, body);
          TP.flash(title + "已写入", false);
          e.target.reset();
          await refresh();
        } catch (ex) {
          TP.flash(ex, true);
        }
      };
    }
    const crossBtn = document.getElementById("btn-cross");
    if (crossBtn) {
      crossBtn.onclick = async () => {
        try {
          const pile = document.getElementById("cross-pile").value.trim();
          const out = await TP.get("/api/gate/snapshot?pile_no=" + encodeURIComponent(pile));
          document.getElementById("cross-out").textContent = JSON.stringify(out, null, 2);
          const readyBox = document.getElementById("readiness-box");
          if (readyBox) TP.renderReadiness(readyBox, out.readiness);
        } catch (ex) {
          TP.flash(ex, true);
        }
      };
    }
    // 行内操作事件委托（表格每次刷新重绘）
    const tableEl = document.getElementById("data-table");
    if (tableEl) {
      tableEl.addEventListener("click", (e) => {
        const btn = e.target.closest("button[data-act]");
        if (!btn || btn.disabled) return;
        if (btn.dataset.act === "revert-draft") onRevert(btn);
        if (btn.dataset.act === "detail") showDetail(btn.dataset.id);
      });
    }
  }

  function start() {
    bind();
    setTimeout(async () => {
      try {
        await TP.boot(title);
        await loadRole();
        await refresh();
      } catch (e) {
        TP.flash(e, true);
      }
    }, 50);
  }
  if (document.readyState === "loading") {
    document.addEventListener("DOMContentLoaded", start);
  } else {
    start();
  }
})();
