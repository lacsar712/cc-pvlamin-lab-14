window.PV = {
  tokenKey: "pvlamin_token",
  getToken() { try { return sessionStorage.getItem(this.tokenKey) || ""; } catch (_) { return ""; } },
  setToken(token) {
    try {
      if (token) sessionStorage.setItem(this.tokenKey, token);
      else sessionStorage.removeItem(this.tokenKey);
    } catch (_) {}
  },
  headers(extra) {
    const h = Object.assign({}, extra || {});
    const token = this.getToken();
    if (token) h["X-Pvlamin-Token"] = token;
    return h;
  },
  wireChrome() {
    const btn = document.getElementById("btn-logout");
    if (btn && !btn.dataset.bound) {
      btn.dataset.bound = "1";
      btn.onclick = async () => {
        try { await this.post("/api/logout", {}); } catch (_) {}
        this.setToken("");
        location.href = "/login";
      };
    }
  },
  async boot(title) {
    this.wireChrome();
    let me = null;
    try { me = await this.get("/api/me"); } catch (_) { me = null; }
    if (!me || !me.user) { location.href = "/login"; return; }
    const banner = document.getElementById("session-banner");
    if (banner) banner.textContent = me.user.username + " · " + me.user.role + (title ? " · " + title : "");
    if (me.user.role !== "dispatcher") {
      document.querySelectorAll("[data-write-only]").forEach((el) => {
        el.style.opacity = .5;
        el.querySelectorAll("input,button,select").forEach(i => i.disabled = true);
      });
    }
    this.renderChainHint();
  },
  renderChainHint() {
    const box = document.getElementById("triage-hint");
    if (!box) return;
    this.get("/api/gate/triage").then((data) => {
      if (!data.items || !data.items.length) {
        box.innerHTML = '<span class="chip ok">当前无阻断提示</span>';
        return;
      }
      box.innerHTML = `<p class="muted">共 ${data.count} 条</p><ul>` +
        data.items.slice(0, 12).map(i => `<li><span class="chip warn">${i.kind}</span> ${i.ref} · ${i.text}</li>`).join("") +
        "</ul>";
    }).catch((e) => { box.textContent = e.message || String(e); });
  },
  renderReadiness(el, readiness) {
    if (!el || !readiness) return;
    el.innerHTML = `<p>${readiness.summary_zh || ""}</p>` + (readiness.checks || []).map(c =>
      `<div class="chip ${c.ok ? "ok" : "warn"}">${c.title}: ${c.ok ? "可继续" : "阻断"}</div> <span class="muted">${c.detail}</span><br/>`
    ).join("");
  },
  async get(url) {
    const r = await fetch(url, { credentials: "same-origin", headers: this.headers() });
    if (r.status === 401) { this.setToken(""); location.href = "/login"; throw new Error("未登录"); }
    return r.json();
  },
  async post(url, body) {
    const r = await fetch(url, {
      method: "POST", credentials: "same-origin",
      headers: this.headers({ "Content-Type": "application/json" }),
      body: JSON.stringify(body || {})
    });
    const data = await r.json().catch(() => ({}));
    if (!r.ok) throw new Error(data.error || ("HTTP " + r.status));
    return data;
  },
  async api(method, url, body) {
    if (method === "GET") return this.get(url);
    const data = await this.post(url, body);
    if (data.token) this.setToken(data.token);
    return data;
  },
  renderTable(el, rows, prefer) {
    if (!el) return;
    if (!rows || !rows.length) { el.innerHTML = "<p class=\"muted\">暂无数据</p>"; return; }
    const keys = prefer && prefer.length ? [...new Set([...prefer, ...Object.keys(rows[0])])] : Object.keys(rows[0]);
    el.innerHTML = "<table><thead><tr>" + keys.map(k => `<th>${k}</th>`).join("") + "</tr></thead><tbody>" +
      rows.map(r => "<tr>" + keys.map(k => `<td>${r[k] ?? ""}</td>`).join("") + "</tr>").join("") + "</tbody></table>";
  },
  async fetchFormalLock() {
    return this.get("/api/gate/formal-lock");
  },
  lockBadge(locked, text) {
    if (locked) return `<span class="lock-badge">${text || "正式锁"}</span>`;
    return `<span class="lock-badge off">${text || "未上锁"}</span>`;
  },
  /* PV14 正式锁三显：层压正式列表 / 试压候补区 / 真空依赖卡片。
     sections 可选 'formal' | 'trial' | 'vacuum'；缺省只渲染汇总徽条。 */
  renderFormalLock(el, data, sections) {
    if (!el || !data) return;
    sections = sections || [];
    const formal = data.formal_batches || [];
    const trial = data.trial_bench || [];
    const shadows = data.shadow_intents || [];
    const deps = data.vacuum_dependencies || [];
    let html = `<p>${this.lockBadge(true, "正式批 " + formal.length)}
      <span class="lock-badge off">试压候补 ${trial.length}</span>
      <span class="lock-badge denied">影子试压票 ${shadows.length}</span></p>`;
    if (sections.includes("formal")) {
      html += `<div class="lock-sub"><h3>层压正式列表（正式锁在挂，禁回改试压）</h3>`;
      if (!formal.length) html += `<p class="muted">暂无正式批</p>`;
      else html += `<table><thead><tr><th>batch_no</th><th>状态</th><th>签发链血缘</th><th>锁</th></tr></thead><tbody>` +
        formal.map(r => `<tr class="locked-row"><td>${r.batch_no}</td><td>${r.status}</td><td>${r.edge_status || ""}</td><td>${this.lockBadge(true)}</td></tr>`).join("") +
        `</tbody></table>`;
      html += `</div>`;
    }
    if (sections.includes("trial")) {
      html += `<div class="lock-sub"><h3>试压候补区（未升正，真空不可读）</h3>`;
      if (!trial.length) html += `<p class="muted">暂无试压候补</p>`;
      else html += `<table><thead><tr><th>batch_no</th><th>状态</th><th>徽</th></tr></thead><tbody>` +
        trial.map(r => `<tr><td>${r.batch_no}</td><td>${r.status}</td><td><span class="lock-badge off">试压</span></td></tr>`).join("") +
        `</tbody></table>`;
      html += `</div>`;
    }
    if (sections.includes("vacuum")) {
      html += `<div class="lock-sub"><h3>真空依赖卡片（只读正式层压集合，禁止双读引用）</h3>`;
      if (!deps.length) html += `<p class="muted">暂无真空段记录</p>`;
      else html += deps.map(d => {
        const cls = d.readable ? "vac-dep" : "vac-dep blocked";
        const state = d.readable
          ? `<span class="vac-state">正式锁在挂 · 可读正式档</span>`
          : `<span class="vac-state">阻断：${(d.blockers || []).join("；") || "未入正式集合"}</span>`;
        return `<div class="${cls}">${d.vac_no} · 引用批 ${d.batch_no} · 真空态 ${d.status} ${state}</div>`;
      }).join("");
      html += `</div>`;
    }
    el.innerHTML = html;
  },
  flash(msg, err) {
    const bar = document.getElementById("flash-bar");
    if (!bar) { alert(msg); return; }
    bar.classList.remove("hidden");
    bar.classList.toggle("err", !!err);
    bar.textContent = String(msg && msg.message ? msg.message : msg);
  }
};
PV.wireChrome();
