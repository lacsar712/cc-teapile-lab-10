/* 渥堆发酵仓 · 出堆干仓
 * f10：干仓旁灯（回改对账灯）读 /api/drystores/lamp，
 * 与 blend_svc 回改闸口、pile_gate 联读锁同口径，已封存不得亮绿。
 */
(function () {
  const api = "/api/drystores";
  const title = "出堆干仓";

  const esc = (s) => String(s == null ? "" : s).replace(/[&<>"']/g, (c) => (
    { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]
  ));

  async function loadLamp() {
    const box = document.getElementById("lamp-box");
    if (!box) return;
    try {
      const lamp = await TP.get("/api/drystores/lamp");
      const c = lamp.summary || {};
      const head =
        '<div class="lamp-head">' +
        '<span class="lamp-count lamp-red">红灯 ' + esc(c.red || 0) + "</span>" +
        '<span class="lamp-count lamp-green">绿灯 ' + esc(c.green || 0) + "</span>" +
        '<span class="lamp-count lamp-amber">黄灯 ' + esc(c.amber || 0) + "</span>" +
        '<span class="muted">' + esc(lamp.title || "回改对账灯") + "</span></div>";
      const rows = (lamp.items || []).map((i) =>
        '<div class="lamp-row lamp-' + esc(i.lamp) + '">' +
        '<span class="lamp-dot" aria-hidden="true"></span>' +
        '<div class="lamp-body"><div class="lamp-line1"><b>' + esc(i.lamp_zh) + "</b> " +
        '<span class="muted">' + esc(i.store_no) + " · " + esc(i.pile_no) +
        " ｜ 拼配 " + esc(i.blend_no || "—") + "（" + esc(i.blend_status || "无") + "）</span></div>" +
        '<div class="muted lamp-reason">' + esc(i.reason || "") +
        (i.deny_count ? " ｜ 账册拒回 " + esc(i.deny_count) + " 次" : "") + "</div></div></div>"
      ).join("");
      const anomalies = (lamp.anomalies || []).map((a) =>
        '<div class="anomaly-line"><span class="chip warn">账实异常 · ' + esc(a.kind) +
        "</span> " + esc(a.ref) + " · " + esc(a.text) + "</div>"
      ).join("");
      box.innerHTML = head +
        '<div class="lamp-list">' + (rows || '<p class="muted">暂无干仓对账行</p>') + "</div>" +
        (anomalies
          ? '<div class="lamp-anomalies"><h3>跨表账实异常</h3>' + anomalies + "</div>"
          : '<p class="muted lamp-ok">跨表账实一致，无同号多行 / 封后影子异常。</p>');
    } catch (e) {
      box.textContent = e.message || String(e);
    }
  }

  async function refresh() {
    const rows = await TP.get(api);
    TP.renderTable(document.getElementById("data-table"), rows.items || [], ["id", "status", "note"]);
    const sum = await TP.get(api + "/summary");
    document.getElementById("summary-box").textContent = JSON.stringify(sum, null, 2);
    await loadLamp();
  }
  function bind() {
    TP.wireChrome();
    document.getElementById("btn-refresh").onclick = () => refresh().catch((e) => TP.flash(e, true));
    document.getElementById("action-form").onsubmit = async (e) => {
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
    document.getElementById("btn-cross").onclick = async () => {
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
  function start() {
    bind();
    setTimeout(async () => {
      try {
        await TP.boot(title);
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
