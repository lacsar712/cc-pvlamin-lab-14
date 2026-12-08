/* 光伏层压台 · 层压批（PV14 正式锁：正式批禁回改试压） */
(function () {
  const api = "/api/batches";
  const title = "层压批";
  let lockNos = new Set();

  async function refresh() {
    const rows = await PV.get(api);
    const items = rows.items || [];
    renderBatchTable(items);
    const [sum, lock] = await Promise.all([
      PV.get(api + "/summary"),
      PV.fetchFormalLock(),
    ]);
    document.getElementById("summary-box").textContent = JSON.stringify(sum, null, 2);
    lockNos = new Set(lock.formal_batch_nos || []);
    PV.renderFormalLock(document.getElementById("formal-lock-box"), lock, ["formal", "trial", "vacuum"]);
    renderBatchTable(items);
  }

  function renderBatchTable(items) {
    const el = document.getElementById("data-table");
    if (!el) return;
    if (!items.length) { el.innerHTML = '<p class="muted">暂无数据</p>'; return; }
    const keys = ["id", "batch_no", "status", "note"];
    el.innerHTML = "<table><thead><tr>" + keys.map(k => `<th>${k}</th>`).join("") +
      "<th>正式锁</th><th>详情</th></tr></thead><tbody>" +
      items.map(r => {
        const locked = lockNos.has(r.batch_no);
        return `<tr class="clickable ${locked ? "locked-row" : ""}" data-id="${r.id}">` +
          keys.map(k => `<td>${r[k] ?? ""}</td>`).join("") +
          `<td>${PV.lockBadge(locked, locked ? "正式锁" : "未上锁")}</td>` +
          `<td><button type="button" class="btn-detail" data-id="${r.id}">批详情</button></td></tr>`;
      }).join("") + "</tbody></table>";
    el.querySelectorAll(".btn-detail").forEach(btn => {
      btn.onclick = (e) => { e.stopPropagation(); showDetail(Number(btn.dataset.id)); };
    });
  }

  async function showDetail(itemId) {
    const panel = document.getElementById("batch-detail");
    try {
      const [item, lock] = await Promise.all([
        PV.get(api + "/" + itemId + "/formal-lock"),
        PV.fetchFormalLock(),
      ]);
      const locked = !!item.locked;
      const bench = (lock.trial_bench || []).some(t => t.id === itemId);
      const shadow = (lock.shadow_intents || []).filter(s => s.batch_no === item.batch_no);
      panel.innerHTML = `
        <div class="detail-panel">
          <h3>批详情 · ${item.batch_no} <span class="muted">#${item.batch_id}</span> ${PV.lockBadge(locked)}</h3>
          <p class="muted">主边档状态：${item.status}；累计回改试压意图：${item.attempts}</p>
          ${item.last_reject ? `<p class="deny-line">拒因：${item.last_reject}</p>` : '<p class="muted">暂无拒因</p>'}
          ${shadow.length ? `<p class="muted">旁路账册影子试压票：${shadow.length} 张（只读历史，非读引用）</p>` : ""}
          <div class="row">
            <button type="button" id="btn-to-trial" ${locked ? "disabled" : ""}>回试压</button>
            <button type="button" id="btn-to-formal" ${locked || bench ? "disabled" : ""}>升正式</button>
          </div>
          <p id="detail-msg" class="muted"></p>
        </div>`;
      const msg = panel.querySelector("#detail-msg");
      panel.querySelector("#btn-to-trial").onclick = async () => {
        try {
          await PV.post(`${api}/${itemId}/status`, { status: "试压" });
          msg.textContent = "已回试压";
        } catch (ex) { msg.textContent = "拒绝：" + (ex.message || ex); }
        await refresh();
        showDetail(itemId);
      };
      panel.querySelector("#btn-to-formal").onclick = async () => {
        try {
          await PV.post(`${api}/${itemId}/status`, { status: "正式" });
          msg.textContent = "已升正并挂正式链血缘边";
        } catch (ex) { msg.textContent = "失败：" + (ex.message || ex); }
        await refresh();
        showDetail(itemId);
      };
    } catch (ex) {
      panel.innerHTML = `<p class="deny-line">详情加载失败：${ex.message || ex}</p>`;
    }
  }

  function bind() {
    PV.wireChrome();
    document.getElementById("btn-refresh").onclick = () => refresh().catch((e) => PV.flash(e, true));
    document.getElementById("action-form").onsubmit = async (e) => {
      e.preventDefault();
      try {
        const fd = new FormData(e.target);
        const body = {};
        fd.forEach((v, k) => { body[k] = v; });
        await PV.post(api, body);
        PV.flash(title + "已写入", false);
        e.target.reset();
        await refresh();
      } catch (ex) { PV.flash(ex, true); }
    };
    document.getElementById("btn-cross").onclick = async () => {
      try {
        const ref = document.getElementById("cross-ref").value.trim();
        const out = await PV.get("/api/gate/snapshot?ref=" + encodeURIComponent(ref));
        document.getElementById("cross-out").textContent = JSON.stringify(out, null, 2);
        PV.renderReadiness(document.getElementById("readiness-box"), out.readiness);
      } catch (ex) { PV.flash(ex, true); }
    };
  }
  function start() {
    bind();
    setTimeout(async () => {
      try { await PV.boot(title); await refresh(); }
      catch (e) { PV.flash(e, true); }
    }, 50);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", start);
  else start();
})();
