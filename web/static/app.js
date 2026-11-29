/* CODShield seller app. Hash routes, plain DOM, every value escaped with esc(). */
(function () {
  const { esc, api, errText, money, toast, ago, copy, busy, shrinkImage, pname } = window.U;
  const t = (...a) => window.I18N.t(...a);
  const $ = (s, el = document) => el.querySelector(s);
  const view = $("#view");
  let me = null;
  let products = null;
  let orderView = "todo";
  let pollTimer = null;
  let draft = null;        // new order form state
  let importRows = null;   // product import review state

  // ---------- shell ----------
  window.I18N.picker($("#lang"), (lang) => {
    if (me) api("/api/seller/settings", { method: "PUT", body: { language: lang } }).catch(() => {});
    route();
  });

  function setTitle(s) { $("#title").textContent = s || "CODShield"; }
  function nav(on) {
    $("#nav").classList.toggle("hidden", !me);
    document.querySelectorAll("[data-nav]").forEach((a) => a.classList.toggle("on", a.dataset.nav === on));
    const more = $('[data-nav="more"]');
    const dot = more.querySelector(".dot");
    if (dot) dot.remove();
    if (me && me.counts.inbox) more.insertAdjacentHTML("beforeend", `<span class="dot">${me.counts.inbox}</span>`);
  }
  function render(html, title, navOn) {
    clearInterval(pollTimer);
    view.innerHTML = html;
    setTitle(title);
    nav(navOn);
    window.I18N.apply(window.I18N.lang);
    window.scrollTo(0, 0);
  }
  function go(hash) { if (location.hash === hash) route(); else location.hash = hash; }

  async function loadMe() {
    try { me = await api("/api/seller/me"); return me; }
    catch (e) { if (e.status === 401) { me = null; return null; } throw e; }
  }

  async function route() {
    const [path, query] = (location.hash.slice(1) || "/orders").split("?");
    const parts = path.split("/").filter(Boolean);
    const q = new URLSearchParams(query || "");
    if (parts[0] === "signup" || parts[0] === "login") return parts[0] === "signup" ? viewSignup() : viewLogin();
    if (!me) {
      try { await loadMe(); } catch (e) { return viewError(e); }
      if (!me) return localStorage.getItem("cs_seller") ? viewLogin() : viewSignup();
      if (!window.I18N.has()) window.I18N.apply(me.language);
    }
    try {
      switch (parts[0]) {
        case "order": return await viewOrder(parts[1]);
        case "new": return await viewNewOrder();
        case "products": return await viewProducts();
        case "import": return viewImport(q.get("t") || "type");
        case "links": return viewLinks();
        case "more": return viewMore();
        case "settings": return viewSettings();
        case "connections": return await viewConnections();
        case "courier": return await viewCourier(parts[1]);
        case "prepaid": return await viewPrepaid();
        case "sync": return await viewSync();
        case "usage": return await viewUsage();
        case "results": return await viewResults();
        case "inbox": return parts[1] ? await viewThread(parts[1]) : await viewInbox();
        case "help": return viewHelp();
        default: return await viewOrders(q.get("v") || orderView);
      }
    } catch (e) {
      if (e.status === 401) { me = null; return viewLogin(); }
      viewError(e);
    }
  }
  window.addEventListener("hashchange", route);

  function viewError(e) {
    render(`<div class="card stack"><p>${esc(errText(e))}</p><button class="btn" id="again">${esc(t("retry"))}</button></div>`, "CODShield", "");
    $("#again").onclick = route;
  }

  // ---------- sign up / log in ----------
  function viewSignup() {
    me = null;
    render(`
      <div class="stack">
        <h1>${esc(t("signup_title"))}</h1>
        <p class="muted">${esc(t("signup_sub"))}</p>
        <form id="f" class="card" novalidate>
          <label for="shop">${esc(t("shop_name"))}</label>
          <input id="shop" name="shop" autocomplete="organization" required maxlength="80">
          <label for="phone">${esc(t("phone"))}</label>
          <input id="phone" name="phone" type="tel" inputmode="tel" autocomplete="tel" placeholder="0300 1234567" required>
          <label for="pin">${esc(t("pin"))}</label>
          <input id="pin" name="pin" type="password" inputmode="numeric" autocomplete="new-password" pattern="[0-9]*" maxlength="8" required>
          <p class="small muted">${esc(t("pin_hint"))}</p>
          <p class="notice bad hidden" id="err"></p>
          <div class="btns"><button class="btn" id="go">${esc(t("signup_btn"))}</button></div>
        </form>
        <p class="center">${esc(t("have_account"))} <a href="#/login">${esc(t("login_link"))}</a></p>
      </div>`, "CODShield", "");
    $("#f").onsubmit = (ev) => {
      ev.preventDefault();
      busy($("#go"), async () => {
        try {
          await api("/api/seller/signup", { body: { shop_name: $("#shop").value.trim(), phone: $("#phone").value.trim(),
            pin: $("#pin").value.trim(), language: window.I18N.lang } });
          localStorage.setItem("cs_seller", "1");
          await loadMe();
          go("#/orders");
        } catch (e) { showErr(e); }
      });
    };
  }

  function viewLogin() {
    me = null;
    render(`
      <div class="stack">
        <h1>${esc(t("login_title"))}</h1>
        <form id="f" class="card" novalidate>
          <label for="phone">${esc(t("phone"))}</label>
          <input id="phone" type="tel" inputmode="tel" autocomplete="tel" placeholder="0300 1234567" required>
          <label for="pin">PIN</label>
          <input id="pin" type="password" inputmode="numeric" autocomplete="current-password" pattern="[0-9]*" maxlength="8" required>
          <p class="notice bad hidden" id="err"></p>
          <div class="btns"><button class="btn" id="go">${esc(t("login_btn"))}</button></div>
        </form>
        <p class="center">${esc(t("no_account"))} <a href="#/signup">${esc(t("signup_link"))}</a></p>
      </div>`, "CODShield", "");
    $("#f").onsubmit = (ev) => {
      ev.preventDefault();
      busy($("#go"), async () => {
        try {
          await api("/api/seller/login", { body: { phone: $("#phone").value.trim(), pin: $("#pin").value.trim() } });
          localStorage.setItem("cs_seller", "1");
          await loadMe();
          if (!window.I18N.has()) window.I18N.apply(me.language);
          go("#/orders");
        } catch (e) { showErr(e); }
      });
    };
  }

  function showErr(e) {
    const el = $("#err");
    if (!el) return toast(errText(e), true);
    el.textContent = errText(e);
    el.classList.remove("hidden");
  }

  // ---------- orders ----------
  const RISK_PILL = { low: "ok", medium: "warn", high: "bad" };
  const STATUS_PILL = { awaiting_confirmation: "warn", needs_human: "bad", cleared: "brand", confirmed: "brand",
    dispatched: "info", delivered: "ok", cancelled: "", refused: "bad", returned: "bad", created: "", scoring: "" };

  function itemsLine(items) { return items.map((i) => `<bdi>${esc(i.qty)} × ${esc(pname(i))}</bdi>`).join("، "); }

  function onboarding() {
    const steps = [
      [me.counts.products > 0, t("step_products"), "#/import"],
      [!!localStorage.getItem("cs_shared"), t("step_share"), "#/links"],
      [me.counts.orders > 0, t("step_first"), "#/new"],
    ];
    if (steps.every((s) => s[0])) return "";
    return `<div class="card"><h2>${esc(t("start_title"))}</h2><ol class="steps">${steps.map(([done, label, href]) =>
      `<li class="${done ? "done" : ""}"><span>${esc(label)}</span>${done ? "" : `<a class="btn small" href="${href}">${esc(t("do_it"))}</a>`}</li>`).join("")}</ol></div>`;
  }

  function actionsFor(o) {
    const b = [];
    if (o.status === "awaiting_confirmation" || o.status === "needs_human") {
      const sent = o.confirm && o.confirm.sent_at;
      b.push(`<button class="btn wa" data-act="send" data-id="${o.id}">${esc(t(sent ? "a_resend" : "a_send_link"))}</button>`);
      b.push(`<div class="btns two"><button class="btn secondary" data-act="confirm" data-id="${o.id}">${esc(t("a_confirmed"))}</button>
              <button class="btn danger" data-act="cancel" data-id="${o.id}">${esc(t("a_cancel"))}</button></div>`);
    } else if (o.status === "cleared" || o.status === "confirmed") {
      b.push(`<button class="btn" data-act="ship" data-id="${o.id}">${esc(t("a_ship"))}</button>`);
    } else if (o.status === "dispatched") {
      b.push(`<div class="btns two"><button class="btn secondary" data-act="out" data-v="delivered" data-id="${o.id}">✅ ${esc(t("a_delivered"))}</button>
              <button class="btn danger" data-act="out" data-v="returned" data-id="${o.id}">↩ ${esc(t("a_returned"))}</button></div>`);
    }
    return b.join("");
  }

  function confirmLine(o) {
    if (!o.confirm || o.confirm.provider !== "link" || !["awaiting_confirmation", "needs_human"].includes(o.status)) return "";
    if (o.confirm.opened_at) return `<p class="small"><span class="pill info">👁 ${esc(t("link_opened"))}</span></p>`;
    if (o.confirm.sent_at) return `<p class="small muted">✓ ${esc(t("link_sent"))} · ${esc(ago(o.confirm.sent_at))}</p>`;
    return "";
  }

  function payPill(o) {
    if (o.payment_mode === "prepaid") return `<span class="pill ok">${esc(t("pill_prepaid"))}</span>`;
    if (o.prepaid_status === "submitted") return `<span class="pill warn">${esc(t("pill_proof"))}</span>`;
    return "";
  }

  function orderCard(o) {
    const risk = o.risk_level ? `<span class="pill ${RISK_PILL[o.risk_level]}">${esc(t("r_" + o.risk_level))}</span>` : "";
    const reasons = (o.risk_level && o.risk_level !== "low" && o.reasons.length)
      ? `<details><summary class="small">${esc(t("why"))}</summary><ul class="reasons">${o.reasons.map((r) => `<li>${esc(window.I18N.reason(r))}</li>`).join("")}</ul></details>` : "";
    return `<article class="card order r-${esc(o.risk_level || "none")}">
      <div class="head"><a href="#/order/${o.id}"><b>${esc(o.customer_name || "—")}</b></a><span class="amt ltr">${esc(money(o.total))}</span></div>
      <div class="items">${itemsLine(o.items)}</div>
      <div class="small muted">${esc([o.area, o.city].filter(Boolean).join("، ") || o.address)} · ${esc(ago(o.created_at))} · ${esc(t("src_" + o.source))}</div>
      <div class="row tight" style="margin-top:6px;gap:6px;flex-wrap:wrap"><span class="pill ${STATUS_PILL[o.status] || ""}">${esc(t("s_" + o.status))}</span>${risk}${payPill(o)}</div>
      ${reasons}${confirmLine(o)}
      <div class="btns">${actionsFor(o)}</div>
    </article>`;
  }

  async function viewOrders(v) {
    orderView = v;
    const data = await api(`/api/seller/orders?view=${encodeURIComponent(v)}`);
    me.counts.orders = Math.max(me.counts.orders, data.orders.length);
    const tabs = ["todo", "shipped", "done", "all"].map((k) =>
      `<button data-v="${k}" class="${k === v ? "on" : ""}">${esc(t("v_" + k))}${k !== "all" && data.counts[k] ? ` (${data.counts[k]})` : ""}</button>`).join("");
    const shipAll = v === "todo" && data.counts.ready > 1
      ? `<button class="btn" id="shipall">${esc(t("ship_all", { n: data.counts.ready }))}</button>` : "";
    const list = data.orders.length ? data.orders.map(orderCard).join("")
      : `<div class="card center muted">${esc(t(v === "todo" ? "empty_todo" : "empty_other"))}</div>`;
    render(`
      ${onboarding()}
      <div class="row" style="margin:12px 0"><div class="grow"><h1 style="margin:0">${esc(t("orders_title"))}</h1>
        <span class="small muted">${esc(t("today_n", { n: me.counts.today }))}</span></div>
        <a class="btn small" href="#/new">${esc(t("new_order"))}</a></div>
      <div class="tabs" role="tablist">${tabs}</div>
      ${shipAll ? `<div style="margin-bottom:12px">${shipAll}</div>` : ""}
      <div id="list">${list}</div>`, me.shop_name, "orders");
    view.querySelectorAll(".tabs button").forEach((b) => (b.onclick = () => go(`#/orders?v=${b.dataset.v}`)));
    if ($("#shipall")) $("#shipall").onclick = (ev) => busy(ev.currentTarget, async () => {
      try { const r = await api("/api/seller/orders/ship-ready", { body: {} }); toast(`✓ ${r.shipped}`); me.usage = r.usage; route(); }
      catch (e) { toast(errText(e), true); }
    });
    bindOrderActions(view);
    // Orders that are still being checked update by themselves.
    if (data.orders.some((o) => o.status === "created" || o.status === "scoring")) {
      pollTimer = setInterval(() => { if (location.hash.startsWith("#/orders") || location.hash === "") route(); }, 4000);
    }
  }

  function bindOrderActions(root) {
    root.querySelectorAll("[data-act]").forEach((btn) => {
      btn.onclick = (ev) => {
        const id = btn.dataset.id, act = btn.dataset.act;
        if (act === "ship") return shipDialog(id);
        if (act === "cancel" && !window.confirm(t("confirm_cancel"))) return;
        busy(ev.currentTarget, async () => {
          try {
            if (act === "send") {
              const r = await api(`/api/seller/orders/${id}/send-link`, { body: {} });
              if (r.whatsapp_url) window.location.href = r.whatsapp_url; else await copy(r.message);
              setTimeout(route, 1500);
              return;
            }
            if (act === "confirm" || act === "cancel") await api(`/api/seller/orders/${id}/decision`, { body: { decision: act } });
            if (act === "out") await api(`/api/seller/orders/${id}/outcome`, { body: { outcome: btn.dataset.v } });
            toast(t("saved"));
            route();
          } catch (e) { toast(errText(e), true); }
        });
      };
    });
  }

  function shipCostLine() {
    const u = me.usage;
    if (u.capped) return t("ship_cost_capped");
    if (u.free_left > 0) return t("ship_cost_free", { n: u.free_left });
    return t("ship_cost_paid", { n: me.plan.price_per_order });
  }

  function shipDialog(id) {
    const manual = me.courier === "manual";
    const wrap = document.createElement("div");
    wrap.className = "card stack";
    wrap.style.cssText = "position:fixed;inset:auto 0 0 0;z-index:30;border-radius:18px 18px 0 0;padding-bottom:calc(16px + env(safe-area-inset-bottom));max-width:640px;margin:0 auto;box-shadow:0 -8px 30px rgba(0,0,0,.2)";
    wrap.innerHTML = `<h2>${esc(t("ship_title"))}</h2>
      ${manual ? `<p class="small muted">${esc(t("ship_manual_help"))}</p>
      <div class="grid2"><div><label for="cn">${esc(t("courier_name"))}</label><input id="cn" maxlength="60" list="couriers" placeholder="TCS / Leopards / M&P" value="${esc(localStorage.getItem("cs_courier") || "")}">
        <datalist id="couriers">${["TCS", "Leopards", "PostEx", "Trax", "M&P"].map((n) => `<option value="${n}">`).join("")}</datalist></div>
      <div><label for="tn">${esc(t("tracking_no"))}</label><input id="tn" maxlength="60" class="ltr"></div></div>` : ""}
      ${manual ? "" : `<p><b>${esc(COURIER_NAMES[me.courier] || me.courier)}</b></p>`}
      <p class="notice small">${esc(shipCostLine())}</p>
      <div class="btns two"><button class="btn secondary" id="no">${esc(t("cancel"))}</button><button class="btn" id="yes">${esc(t("ship_now"))}</button></div>`;
    document.body.appendChild(wrap);
    $("#no", wrap).onclick = () => wrap.remove();
    $("#yes", wrap).onclick = (ev) => busy(ev.currentTarget, async () => {
      const body = {};
      if (manual) {
        body.courier_name = $("#cn", wrap).value.trim() || null;
        body.tracking_no = $("#tn", wrap).value.trim() || null;
        if (body.courier_name) localStorage.setItem("cs_courier", body.courier_name);
      }
      try { const r = await api(`/api/seller/orders/${id}/ship`, { body }); me.usage = r.usage; wrap.remove(); toast(t("saved")); route(); }
      catch (e) { toast(errText(e), true); }
    });
  }

  function deliveryCard(o) {
    const d = o.delivery;
    const events = (o.tracking || []).map((e) => `<li>${esc(e.status)} <span class="muted small">· ${esc(ago(e.at))}</span></li>`).join("");
    return `<div class="card"><dl class="kv"><dt>${esc(t("courier"))}</dt><dd>${esc(d.courier)}</dd>
        ${d.tracking_no ? `<dt>${esc(t("tracking"))}</dt><dd class="ltr">${esc(d.tracking_no)}</dd>` : ""}
        ${d.courier_status ? `<dt>${esc(t("tr_status"))}</dt><dd><b>${esc(d.courier_status)}</b></dd>` : ""}</dl>
      ${d.poll_error ? `<p class="notice bad small">${esc(t("tr_error", { e: d.poll_error }))}</p>` : ""}
      <div class="btns two">${d.api && o.status === "dispatched" ? `<button class="btn secondary" id="trk">🔄 ${esc(t("tr_refresh"))}</button>` : ""}
        ${d.can_label ? `<a class="btn secondary" href="/api/seller/orders/${o.id}/label" target="_blank" rel="noopener">🏷️ ${esc(t("tr_label"))}</a>` : ""}</div>
      ${events ? `<h3 style="margin-top:12px">${esc(t("tr_updates"))}</h3><ul class="reasons">${events}</ul>` : ""}</div>`;
  }

  function prepaidCard(o) {
    const p = o.prepaid;
    let body = "";
    if (p.status === "submitted") {
      body = `<p class="notice warn">${esc(t("pp_submitted"))}</p>
        <dl class="kv"><dt>${esc(t("pp_ref"))}</dt><dd class="ltr">${esc(p.reference || "")}</dd><dt>${esc(t("total"))}</dt><dd class="ltr">${esc(money(p.amount))}</dd></dl>
        ${p.has_proof ? `<p><a href="/api/seller/orders/${o.id}/prepaid/proof" target="_blank" rel="noopener">${esc(t("pp_proof"))}</a></p>` : ""}
        <div class="btns two"><button class="btn" data-pp="received">✅ ${esc(t("pp_received"))}</button>
          <button class="btn danger" data-pp="not_received">${esc(t("pp_not_received"))}</button></div>`;
    } else if (p.status === "paid") {
      body = `<p class="notice ${p.test ? "warn" : "ok"}">${esc(t(p.test ? "pp_test" : "pp_paid"))}</p>`;
    } else if (p.status === "rejected") {
      body = `<p class="muted">${esc(t("pp_rejected"))}</p>`;
    } else {
      body = `<p class="muted small">${esc(p.method)} · ${esc(p.status)}</p>`;
    }
    return `<div class="card"><h3>${esc(t("pp_title"))}</h3>${body}</div>`;
  }

  async function viewOrder(id) {
    const o = await api(`/api/seller/orders/${encodeURIComponent(id)}`);
    const phone = o.phone || "";
    const flags = (o.address_flags || []).map((f) => `<span class="pill warn">${esc(t("f_" + f))}</span>`).join(" ");
    const hist = o.history.map((h) => `<li>${esc(t("s_" + h.status))} <span class="muted small">· ${esc(new Date(h.at).toLocaleString())}</span></li>`).join("");
    render(`
      <p><a href="#/orders">← ${esc(t("back"))}</a></p>
      <div class="card order r-${esc(o.risk_level || "none")}">
        <div class="head"><h1 style="margin:0">${esc(o.customer_name)}</h1><span class="amt ltr">${esc(money(o.total))}</span></div>
        <p class="small muted">#${esc(o.ref)} · ${esc(t("src_" + o.source))} · ${esc(ago(o.created_at))}</p>
        <span class="pill ${STATUS_PILL[o.status] || ""}">${esc(t("s_" + o.status))}</span>
        ${o.risk_level ? `<span class="pill ${RISK_PILL[o.risk_level]}">${esc(t("r_" + o.risk_level))}</span>` : ""}
        ${confirmLine(o)}
        <div class="btns">${actionsFor(o)}</div>
      </div>
      <div class="card"><dl class="kv">
        <dt>${esc(t("items"))}</dt><dd>${o.items.map((i) => `<bdi>${esc(i.qty)} × ${esc(pname(i))}</bdi> <span class="muted ltr">@ ${esc(money(i.unit_price))}</span>`).join("<br>")}</dd>
        <dt>${esc(t("total"))}</dt><dd><b class="ltr">${esc(money(o.total))}</b> <span class="small muted">${esc(t("cod"))}</span></dd>
        <dt>${esc(t("address"))}</dt><dd>${esc(o.address)}${flags ? `<div>${flags}</div>` : ""}</dd>
        <dt>${esc(t("customer"))}</dt><dd class="ltr">${esc(phone)}</dd>
      </dl>
      ${phone ? `<div class="btns two"><a class="btn secondary" href="tel:${esc(phone)}">📞 ${esc(t("a_call"))}</a>
        <a class="btn secondary" href="https://wa.me/${esc(phone.replace("+", ""))}" target="_blank" rel="noopener">💬 ${esc(t("a_whatsapp"))}</a></div>` : ""}
      </div>
      ${o.reasons.length ? `<div class="card"><h3>${esc(t("risk"))} <span class="muted small ltr">${o.risk_score ?? ""}</span></h3><ul class="reasons">${o.reasons.map((r) => `<li>${esc(window.I18N.reason(r))}</li>`).join("")}</ul></div>` : ""}
      ${o.prepaid ? prepaidCard(o) : ""}
      ${o.delivery ? deliveryCard(o) : ""}
      <div class="card"><h3>${esc(t("history"))}</h3><ul class="reasons">${hist}</ul></div>`, `#${o.ref}`, "orders");
    bindOrderActions(view);
    if ($("#trk")) $("#trk").onclick = (ev) => busy(ev.currentTarget, async () => {
      try { await api(`/api/seller/orders/${o.id}/track`, { body: {} }); route(); } catch (e) { toast(errText(e), true); }
    });
    view.querySelectorAll("[data-pp]").forEach((b) => (b.onclick = (ev) => busy(ev.currentTarget, async () => {
      try { await api(`/api/seller/orders/${o.id}/prepaid`, { body: { decision: b.dataset.pp } }); toast(t("saved")); route(); }
      catch (e) { toast(errText(e), true); }
    })));
    if (o.status === "created" || o.status === "scoring") pollTimer = setInterval(() => { if (location.hash.startsWith("#/order/")) route(); }, 3000);
  }

  // ---------- new order: paste a chat or type it ----------
  async function ensureProducts() {
    if (!products) products = (await api("/api/seller/products")).products;
    return products.filter((p) => p.active);
  }

  async function viewNewOrder() {
    const list = await ensureProducts();
    if (!list.length) {
      return render(`<div class="card stack"><p>${esc(t("need_products"))}</p><a class="btn" href="#/import">${esc(t("add_products"))}</a></div>`, t("new_title"), "orders");
    }
    draft = draft || { mode: "paste", customer_name: "", phone: "", address: "", items: [] };
    const tabs = ["paste", "manual"].map((m) => `<button data-m="${m}" class="${draft.mode === m ? "on" : ""}">${esc(t("tab_" + m))}</button>`).join("");
    const opts = (sel) => `<option value="">${esc(t("pick_product"))}</option>` + list.map((p) =>
      `<option value="${p.id}" ${p.id === sel ? "selected" : ""}>${esc(pname(p))} — ${esc(money(p.price))}${p.stock <= 0 ? " (" + esc(t("out_of_stock")) + ")" : ""}</option>`).join("");
    if (!draft.items.length) draft.items = [{ product_id: "", qty: 1 }];
    const lines = draft.items.map((it, i) => `<div class="row" style="margin-bottom:8px">
        <select data-i="${i}" class="grow pp">${opts(it.product_id)}</select>
        <div class="qty" style="flex:0 0 auto"><button type="button" data-q="-1" data-i="${i}">−</button><span>${it.qty}</span><button type="button" data-q="1" data-i="${i}">+</button></div>
      </div>`).join("");
    const total = draft.items.reduce((s, it) => { const p = list.find((x) => x.id === it.product_id); return s + (p ? Number(p.price) * it.qty : 0); }, 0);
    render(`
      <p><a href="#/orders">← ${esc(t("back"))}</a></p>
      <h1>${esc(t("new_title"))}</h1>
      <div class="tabs">${tabs}</div>
      ${draft.mode === "paste" ? `<div class="card stack" id="pastebox">
        <p class="small muted">${esc(t("paste_help"))}</p>
        <textarea id="chat" data-tp="paste_ph" maxlength="6000"></textarea>
        <button class="btn" id="read">${esc(t("read_chat"))}</button></div>` : ""}
      <form class="card" id="of" novalidate>
        ${draft.missing && draft.missing.length ? `<p class="notice warn">${esc(t("check_these", { list: draft.missing.map((m) => t("m_" + m)).join("، ") }))}</p>` : ""}
        <label for="cn">${esc(t("c_name"))}</label><input id="cn" value="${esc(draft.customer_name)}" maxlength="120">
        <label for="cp">${esc(t("c_phone"))}</label><input id="cp" type="tel" inputmode="tel" value="${esc(draft.phone)}" placeholder="0300 1234567">
        <label for="ca">${esc(t("c_address"))}</label><textarea id="ca" style="min-height:90px" maxlength="400">${esc(draft.address)}</textarea>
        <label>${esc(t("items"))}</label>${lines}
        <button type="button" class="btn ghost small" id="more">${esc(t("add_item"))}</button>
        <p class="row"><b>${esc(t("total"))}</b><b class="ltr" style="text-align:end">${esc(money(total))}</b></p>
        <p class="notice bad hidden" id="err"></p>
        <button class="btn" id="mk">${esc(t("create_order"))}</button>
      </form>`, t("new_title"), "orders");
    const keep = () => { draft.customer_name = $("#cn").value; draft.phone = $("#cp").value; draft.address = $("#ca").value; };
    view.querySelectorAll(".tabs button").forEach((b) => (b.onclick = () => { keep(); draft.mode = b.dataset.m; viewNewOrder(); }));
    view.querySelectorAll(".pp").forEach((s) => (s.onchange = () => { keep(); draft.items[+s.dataset.i].product_id = s.value; viewNewOrder(); }));
    view.querySelectorAll("[data-q]").forEach((b) => (b.onclick = () => {
      keep(); const it = draft.items[+b.dataset.i]; it.qty = Math.max(0, Math.min(20, it.qty + +b.dataset.q));
      if (it.qty === 0) draft.items.splice(+b.dataset.i, 1);
      viewNewOrder();
    }));
    $("#more").onclick = () => { keep(); draft.items.push({ product_id: "", qty: 1 }); viewNewOrder(); };
    if ($("#read")) $("#read").onclick = (ev) => busy(ev.currentTarget, async () => {
      const text = $("#chat").value.trim();
      if (text.length < 5) return;
      try {
        const d = await api("/api/seller/orders/parse-chat", { body: { text } });
        draft = { mode: "paste", customer_name: d.customer_name, phone: d.phone, address: d.address,
          items: d.items.length ? d.items : [{ product_id: "", qty: 1 }], missing: d.missing };
        viewNewOrder();
      } catch (e) { toast(errText(e), true); }
    });
    $("#of").onsubmit = (ev) => {
      ev.preventDefault(); keep();
      busy($("#mk"), async () => {
        const items = draft.items.filter((i) => i.product_id && i.qty > 0);
        try {
          const r = await api("/api/seller/orders", { body: { customer_name: draft.customer_name.trim(), phone: draft.phone.trim(),
            address: draft.address.trim(), items, source: draft.mode === "paste" ? "paste" : "manual" } });
          draft = null; products = null; me.counts.orders += 1; me.counts.today += 1;
          toast(t("created"));
          go(`#/order/${r.id}`);
        } catch (e) { showErr(e); }
      });
    };
  }

  // ---------- products ----------
  async function viewProducts() {
    products = (await api("/api/seller/products")).products;
    me.counts.products = products.filter((p) => p.active).length;
    const list = products.length ? products.map((p) => `
      <div class="card prod" style="${p.active ? "" : "opacity:.6"}">
        ${p.image_urls[0] ? `<img src="${esc(p.image_urls[0])}" alt="" loading="lazy">` : `<div class="ph"></div>`}
        <div class="grow"><b>${esc(pname(p))}</b><div class="small muted"><span class="ltr">${esc(money(p.price))}</span> ·
          ${p.stock > 0 ? esc(t("in_stock_n", { n: p.stock })) : `<span class="pill bad">${esc(t("out_of_stock"))}</span>`}
          ${p.active ? "" : ` · ${esc(t("hidden"))}`}</div></div>
        <button class="btn secondary small" data-edit="${p.id}">${esc(t("edit"))}</button>
      </div>`).join("") : `<div class="card center muted">${esc(t("no_products"))}</div>`;
    render(`<div class="row" style="margin-bottom:12px"><h1 class="grow" style="margin:0">${esc(t("products_title"))}</h1>
        <a class="btn small" href="#/import">${esc(t("add_products"))}</a></div>${list}`, me.shop_name, "products");
    view.querySelectorAll("[data-edit]").forEach((b) => (b.onclick = () => editProduct(products.find((p) => p.id === b.dataset.edit))));
  }

  function editProduct(p) {
    const box = document.createElement("div");
    box.className = "card stack";
    box.style.cssText = "position:fixed;inset:auto 0 0 0;z-index:30;border-radius:18px 18px 0 0;max-height:92vh;overflow:auto;max-width:640px;margin:0 auto;padding-bottom:calc(16px + env(safe-area-inset-bottom));box-shadow:0 -8px 30px rgba(0,0,0,.2)";
    box.innerHTML = `<h2>${esc(pname(p))}</h2>
      <label for="pn">${esc(t("name"))}</label><input id="pn" value="${esc(p.name)}" maxlength="200">
      <label for="pu">${esc(t("name_ur"))} <span class="muted small">${esc(t("optional"))}</span></label><input id="pu" dir="rtl" value="${esc(p.name_ur || "")}" maxlength="200">
      <div class="grid2"><div><label for="pp">${esc(t("price"))}</label><input id="pp" inputmode="numeric" value="${esc(Number(p.price))}"></div>
        <div><label for="ps">${esc(t("stock"))}</label><input id="ps" inputmode="numeric" value="${esc(p.stock)}"></div></div>
      <label for="pd">${esc(t("description"))} <span class="muted small">${esc(t("optional"))}</span></label><textarea id="pd" style="min-height:80px" maxlength="3000">${esc(p.description)}</textarea>
      <label>${esc(t("photo"))}</label>
      <div class="row tight">${p.image_urls[0] ? `<img src="${esc(p.image_urls[0])}" alt="" style="width:64px;height:64px;border-radius:10px;object-fit:cover">` : ""}
        <label class="btn secondary small" style="margin:0">${esc(t("add_photo"))}<input type="file" accept="image/*" id="pi" class="hidden"></label></div>
      <div class="btns two"><button class="btn secondary" id="ph">${esc(t(p.active ? "hide" : "show"))}</button><button class="btn" id="psv">${esc(t("save"))}</button></div>
      <button class="btn ghost" id="px">${esc(t("cancel"))}</button>`;
    document.body.appendChild(box);
    let images = p.image_urls.slice();
    $("#px", box).onclick = () => box.remove();
    $("#pi", box).onchange = async (ev) => {
      const f = ev.target.files[0]; if (!f) return;
      toast(t("uploading"));
      try { const blob = await shrinkImage(f); const r = await api("/api/seller/products/images", { raw: blob, type: "image/jpeg" }); images = [r.url, ...images].slice(0, 8); toast(t("saved")); }
      catch (e) { toast(errText(e), true); }
    };
    const save = (extra) => api(`/api/seller/products/${p.id}`, { method: "PUT", body: Object.assign({
      name: $("#pn", box).value.trim(), name_ur: $("#pu", box).value.trim() || null,
      price: Number($("#pp", box).value), stock: parseInt($("#ps", box).value, 10) || 0,
      description: $("#pd", box).value.trim(), image_urls: images }, extra || {}) });
    $("#psv", box).onclick = (ev) => busy(ev.currentTarget, async () => { try { await save(); box.remove(); toast(t("saved")); viewProducts(); } catch (e) { toast(errText(e), true); } });
    $("#ph", box).onclick = (ev) => busy(ev.currentTarget, async () => { try { await save({ active: !p.active }); box.remove(); viewProducts(); } catch (e) { toast(errText(e), true); } });
  }

  // ---------- product import with review ----------
  function viewImport(tab) {
    const tabs = ["type", "file", "photo", "voice"].map((k) => `<button data-t2="${k}" class="${k === tab ? "on" : ""}">${esc(t("t_" + k))}</button>`).join("");
    const aiOff = !me.ai_enabled && (tab === "photo" || tab === "voice");
    let body = "";
    if (tab === "type") body = `<p class="small muted">${esc(t("type_help"))}</p>
        <textarea id="tx" placeholder="${esc(t("type_example"))}" maxlength="20000"></textarea>
        <button class="btn" id="rd">${esc(t("read_list"))}</button>`;
    if (tab === "file") body = `<p class="small muted">${esc(t("file_help"))}</p>
        <label class="btn secondary">${esc(t("choose_file"))}<input type="file" id="fl" accept=".csv,.tsv,.txt,text/csv,text/plain" class="hidden"></label>`;
    if (tab === "photo") body = aiOff ? `<p class="notice warn">${esc(t("ai_off"))}</p>` : `<p class="small muted">${esc(t("photo_help"))}</p>
        <label class="btn">📷 ${esc(t("take_photo"))}<input type="file" id="fl" accept="image/*" capture="environment" class="hidden"></label>`;
    if (tab === "voice") body = aiOff ? `<p class="notice warn">${esc(t("ai_off"))}</p>` : `<p class="small muted">${esc(t("voice_help"))}</p>
        <button class="btn" id="rec">🎙 ${esc(t("record"))}</button>
        <label class="btn secondary">${esc(t("choose_voice"))}<input type="file" id="fl" accept="audio/*,.opus,.ogg,.m4a,.mp3" class="hidden"></label>`;
    render(`<p><a href="#/products">← ${esc(t("back"))}</a></p><h1>${esc(t("import_title"))}</h1>
      <div class="tabs">${tabs}</div><div class="card stack">${body}</div><div id="review"></div>`, t("import_title"), "products");
    view.querySelectorAll("[data-t2]").forEach((b) => (b.onclick = () => go(`#/import?t=${b.dataset.t2}`)));
    if ($("#rd")) $("#rd").onclick = (ev) => busy(ev.currentTarget, async () => {
      const text = $("#tx").value.trim(); if (!text) return;
      try { showReview((await api("/api/seller/products/parse", { body: { text } })).rows); } catch (e) { toast(errText(e), true); }
    });
    if ($("#fl")) $("#fl").onchange = async (ev) => {
      let f = ev.target.files[0]; if (!f) return;
      const label = ev.target.closest("label");
      await busy(label, async () => {
        try {
          let type = f.type || (f.name.endsWith(".opus") || f.name.endsWith(".ogg") ? "audio/ogg" : "text/csv");
          if (type.startsWith("image/")) { f = await shrinkImage(f, 1800, 0.85); type = "image/jpeg"; }
          const r = await api("/api/seller/products/parse-file", { raw: f, type });
          showReview(r.rows);
        } catch (e) { toast(errText(e), true); }
      });
    };
    if ($("#rec")) $("#rec").onclick = (ev) => recordVoice(ev.currentTarget);
  }

  let recorder = null;
  async function recordVoice(btn) {
    if (recorder) { recorder.stop(); return; }
    let stream;
    try { stream = await navigator.mediaDevices.getUserMedia({ audio: true }); } catch (e) { return toast(t("error"), true); }
    const types = ["audio/ogg;codecs=opus", "audio/webm;codecs=opus", "audio/mp4"];
    const mimeType = types.find((m) => window.MediaRecorder && MediaRecorder.isTypeSupported(m));
    recorder = new MediaRecorder(stream, mimeType ? { mimeType } : undefined);
    const chunks = [];
    recorder.ondataavailable = (e) => chunks.push(e.data);
    recorder.onstop = async () => {
      stream.getTracks().forEach((tr) => tr.stop());
      const type = (recorder.mimeType || "audio/webm").split(";")[0];
      recorder = null;
      btn.textContent = "🎙 " + t("record");
      await busy(btn, async () => {
        try { showReview((await api("/api/seller/products/parse-file", { raw: new Blob(chunks, { type }), type })).rows); }
        catch (e) { toast(errText(e), true); }
      });
    };
    recorder.start();
    btn.textContent = "⏹ " + t("stop");
  }

  function showReview(rows) {
    importRows = rows.map((r) => Object.assign({}, r));
    const box = $("#review");
    if (!importRows.length) { box.innerHTML = `<p class="notice warn" style="margin-top:12px">${esc(t("nothing_found"))}</p>`; return; }
    const draw = () => {
      box.innerHTML = `<div class="card" style="margin-top:12px"><h2>${esc(t("review_title"))}</h2>
        <p class="small muted">${esc(t("review_help"))}</p>
        ${importRows.map((r, i) => `<div class="review-row ${r.stock_guessed || r.needs_review ? "flag" : ""}">
          <input class="nm ${r.name ? "" : "f"}" data-k="name" data-i="${i}" dir="auto" value="${esc(r.name)}" aria-label="${esc(t("name"))}" placeholder="${esc(t("name"))}">
          <div><span class="lbl">${esc(t("price"))}</span><input data-k="price" data-i="${i}" inputmode="numeric" value="${esc(r.price ?? "")}" ${r.price ? "" : 'class="f"'}></div>
          <div><span class="lbl">${esc(t("stock"))}</span><input data-k="stock" data-i="${i}" inputmode="numeric" value="${esc(r.stock)}" ${r.stock_guessed ? 'class="f"' : ""}></div>
          <button class="icon-btn" data-del="${i}" aria-label="remove" style="align-self:end">✕</button></div>`).join("")}
        <button class="btn ghost small" id="addrow">${esc(t("add_row"))}</button>
        <div class="btns"><button class="btn" id="saveall">${esc(t("save_n", { n: importRows.length }))}</button></div></div>`;
      box.querySelectorAll("input[data-k]").forEach((inp) => (inp.oninput = () => {
        const r = importRows[+inp.dataset.i]; const k = inp.dataset.k;
        r[k] = k === "name" ? inp.value : inp.value.replace(/[^\d.]/g, "");
        if (k === "stock") r.stock_guessed = false;
        inp.classList.remove("f");
      }));
      box.querySelectorAll("[data-del]").forEach((b) => (b.onclick = () => { importRows.splice(+b.dataset.del, 1); draw(); }));
      $("#addrow", box).onclick = () => { importRows.push({ name: "", price: "", stock: 10, stock_guessed: true }); draw(); };
      $("#saveall", box).onclick = (ev) => busy(ev.currentTarget, async () => {
        const list = importRows.filter((r) => String(r.name).trim() && Number(r.price) > 0).map((r) => ({
          name: String(r.name).trim(), name_ur: r.name_ur || null, price: Number(r.price), stock: parseInt(r.stock, 10) || 0 }));
        if (!list.length) return toast(t("nothing_found"), true);
        try { await api("/api/seller/products", { body: { products: list } }); products = null; toast(t("saved")); go("#/products"); }
        catch (e) { toast(errText(e), true); }
      });
    };
    draw();
    box.scrollIntoView({ behavior: "smooth" });
  }

  // ---------- links ----------
  function viewLinks() {
    const card = (key, help, url) => `<div class="card stack"><h2>${esc(t(key))}</h2><p class="small muted">${esc(t(help))}</p>
      <div class="linkbox">${esc(url)}</div>
      <div class="btns two"><button class="btn secondary" data-copy="${esc(url)}">${esc(t("copy"))}</button>
      <a class="btn wa" data-share href="https://wa.me/?text=${encodeURIComponent(t("status_text", { url }))}" target="_blank" rel="noopener">${esc(t("share_wa"))}</a></div>
      <a class="btn ghost" href="${esc(url)}" target="_blank" rel="noopener">${esc(t("open"))} ↗</a></div>`;
    render(`<h1>${esc(t("links_title"))}</h1>${card("shop_link", "shop_link_help", me.links.shop)}${card("chat_link", "chat_link_help", me.links.chat)}`, me.shop_name, "links");
    view.querySelectorAll("[data-copy]").forEach((b) => (b.onclick = () => { copy(b.dataset.copy); localStorage.setItem("cs_shared", "1"); }));
    view.querySelectorAll("[data-share]").forEach((a) => a.addEventListener("click", () => localStorage.setItem("cs_shared", "1")));
  }

  // ---------- more ----------
  function viewMore() {
    const item = (href, key, extra) => `<a class="btn secondary" href="${href}" style="justify-content:space-between"><span>${esc(t(key))}</span><span>${extra || "›"}</span></a>`;
    render(`<h1>${esc(t("more_title"))}</h1><div class="btns">
      ${item("#/results", "m_results")}${item("#/usage", "m_usage")}
      ${item("#/inbox", "m_inbox", me.counts.inbox ? `<span class="pill bad">${me.counts.inbox}</span>` : "›")}
      ${item("#/connections", "m_connections")}${item("#/sync", "m_sync")}
      ${item("#/settings", "m_settings")}${item("#/help", "m_help")}
      <button class="btn ghost" id="out">${esc(t("logout"))}</button></div>`, me.shop_name, "more");
    $("#out").onclick = async () => { await api("/api/seller/logout", { body: {} }).catch(() => {}); me = null; go("#/login"); };
  }

  function viewSettings() {
    const radio = (name, value, label, on) => `<label class="card row tight" style="margin:8px 0;font-weight:500;cursor:pointer">
      <input type="radio" name="${name}" value="${value}" ${on ? "checked" : ""} style="width:22px;min-height:22px;flex:0 0 22px"> <span class="grow">${esc(t(label))}</span></label>`;
    render(`<p><a href="#/more">← ${esc(t("back"))}</a></p><h1>${esc(t("settings_title"))}</h1>
      <form id="sf" class="stack" novalidate>
        <div class="card"><label for="sn">${esc(t("shop_name"))}</label><input id="sn" value="${esc(me.shop_name)}" maxlength="80">
          <label>${esc(t("language"))}</label>
          <div class="btns three">${[["roman", "Roman Urdu"], ["ur", "اردو"], ["en", "English"]].map(([l, n]) =>
            `<button type="button" class="btn ${window.I18N.lang === l ? "" : "secondary"}" data-l="${l}">${n}</button>`).join("")}</div></div>
        <div class="card"><h3>${esc(t("confirm_method"))}</h3>
          ${radio("cm", "link", "cm_link", me.confirm_method === "link")}${radio("cm", "none", "cm_none", me.confirm_method === "none")}
          ${radio("cm", "call", "cm_call", me.confirm_method === "call")}</div>
        <a class="card row" href="#/connections" style="text-decoration:none;color:inherit"><span class="grow"><b>${esc(t("courier_setting"))}</b><br>
          <span class="small muted">${esc(COURIER_NAMES[me.courier] || me.courier)}</span></span><span>›</span></a>
        <div class="card"><label for="bl">${esc(t("baseline"))}</label><input id="bl" inputmode="numeric" value="${esc(me.baseline_return_pct ?? "")}" placeholder="25">
          <label for="rc">${esc(t("return_cost"))}</label><input id="rc" inputmode="numeric" value="${esc(me.return_cost_rs ?? "")}" placeholder="400">
          <p class="small muted">${esc(t("baseline_help"))}</p></div>
        <button class="btn" id="ss">${esc(t("save"))}</button>
      </form>`, t("settings_title"), "more");
    view.querySelectorAll("[data-l]").forEach((b) => (b.onclick = () => { window.I18N.apply(b.dataset.l); viewSettings(); }));
    $("#sf").onsubmit = (ev) => {
      ev.preventDefault();
      busy($("#ss"), async () => {
        const num = (v) => (v.trim() === "" ? null : Number(v));
        const body = { shop_name: $("#sn").value.trim(), language: window.I18N.lang,
          confirm_method: view.querySelector('input[name="cm"]:checked').value,
          baseline_return_pct: num($("#bl").value), return_cost_rs: num($("#rc").value) };
        try { await api("/api/seller/settings", { method: "PUT", body }); await loadMe(); toast(t("saved")); go("#/more"); }
        catch (e) { toast(errText(e), true); }
      });
    };
  }

  async function viewUsage() {
    const [u, b] = await Promise.all([api("/api/seller/usage"), api("/api/seller/bills")]);
    const p = u.plan, m = u.month;
    render(`<p><a href="#/more">← ${esc(t("back"))}</a></p><h1>${esc(t("usage_title"))}</h1>
      <div class="card"><ul class="reasons" style="color:var(--ink);font-size:1rem">
        <li>${esc(t("plan_line1", { free: p.free_orders }))}</li><li>${esc(t("plan_line2", { price: p.price_per_order }))}</li>
        <li>${esc(t("plan_line3", { cap: p.monthly_cap.toLocaleString("en-PK") }))}</li><li>${esc(t("plan_line4"))}</li></ul></div>
      <div class="card"><h2>${esc(t("this_month"))}</h2><div class="grid2">
        <div class="stat"><b>${m.shipped}</b><span class="small muted">${esc(t("shipped_n"))}</span></div>
        <div class="stat"><b>${m.free_left}</b><span class="small muted">${esc(t("free_left"))}</span></div></div>
        <hr><p class="row"><b>${esc(t("bill"))}</b><b class="ltr" style="text-align:end">${esc(money(m.bill_rs))}</b></p>
        ${b.enabled ? "" : `<p class="notice small">${esc(t("no_payment_yet"))}</p>`}</div>
      ${b.enabled && b.bills.length ? billsCard(b) : ""}
      ${u.history.length ? `<div class="card"><h3>${esc(t("history_months"))}</h3>${u.history.map((h) =>
        `<p class="row"><span class="ltr">${esc(h.month)}</span><span>${h.shipped}</span><span class="ltr" style="text-align:end">${esc(money(h.bill_rs))}</span></p>`).join("")}</div>` : ""}`,
      t("usage_title"), "more");
    bindBills();
  }

  function billsCard(b) {
    const state = { paid: "bill_paid", submitted: "bill_submitted", running: "bill_running", open: "bill_open" };
    return `<div class="card"><h2>${esc(t("bill_title"))}</h2>${b.bills.map((x) => `<div class="card" style="margin:10px 0">
      <p class="row"><b class="ltr">${esc(x.month)}</b><b class="ltr" style="text-align:end">${esc(money(x.bill_rs))}</b></p>
      <span class="pill ${x.state === "paid" ? "ok" : x.state === "open" ? "warn" : "info"}">${esc(t(state[x.state]))}</span>
      ${x.test_payment ? `<p class="small muted">${esc(t("bill_test_paid"))}</p>` : ""}
      ${x.last && x.last.status === "rejected" ? `<p class="small notice bad">${esc(t("bill_rejected", { note: x.last.note || "" }))}</p>` : ""}
      ${x.state === "open" ? `<div class="stack" style="margin-top:10px">
        ${b.methods.includes("manual") ? `<p class="small">${esc(t("bill_pay_to", { to: b.pay_to }))}</p>
          <label>${esc(t("bill_ref"))}</label><input class="ltr" data-ref="${esc(x.month)}" maxlength="80">
          <label>${esc(t("bill_screenshot"))}</label><input type="file" accept="image/*" data-shot="${esc(x.month)}">
          <button class="btn secondary" data-send="${esc(x.month)}">${esc(t("bill_send"))}</button>` : ""}
        ${b.methods.filter((m) => m !== "manual").map((m) => `<button class="btn" data-pay="${esc(x.month)}" data-m="${m}">${esc(t("bill_pay_" + m))}</button>`).join("")}
      </div>` : ""}</div>`).join("")}</div>`;
  }

  function submitHosted(start) {
    if (start.kind === "redirect") { window.location.href = start.url; return; }
    const f = document.createElement("form");
    f.method = "post"; f.action = start.url;
    for (const [k, v] of Object.entries(start.fields)) {
      const i = document.createElement("input"); i.type = "hidden"; i.name = k; i.value = v; f.appendChild(i);
    }
    document.body.appendChild(f); f.submit();
  }

  function bindBills() {
    view.querySelectorAll("[data-send]").forEach((btn) => (btn.onclick = (ev) => busy(ev.currentTarget, async () => {
      const month = btn.dataset.send;
      const file = view.querySelector(`[data-shot="${month}"]`).files[0];
      const ref = view.querySelector(`[data-ref="${month}"]`).value.trim();
      if (!file) return toast(t("e_bad_image"), true);
      try {
        const blob = await shrinkImage(file, 1600, 0.85);
        await api(`/api/seller/bills/${month}/manual?reference=${encodeURIComponent(ref)}`, { raw: blob, type: "image/jpeg" });
        toast(t("bill_sent")); route();
      } catch (e) { toast(errText(e), true); }
    })));
    view.querySelectorAll("[data-pay]").forEach((btn) => (btn.onclick = (ev) => busy(ev.currentTarget, async () => {
      try { submitHosted(await api(`/api/seller/bills/${btn.dataset.pay}/start`, { body: { method: btn.dataset.m } })); }
      catch (e) { toast(errText(e), true); }
    })));
  }

  async function viewResults() {
    const r = await api("/api/seller/results");
    const stat = (n, key) => `<div class="card stat"><b>${esc(n)}</b><span class="small muted">${esc(t(key))}</span></div>`;
    const rate = r.return_rate_pct == null ? t("r_none") : `${r.return_rate_pct}%`;
    render(`<p><a href="#/more">← ${esc(t("back"))}</a></p><h1>${esc(t("results_title"))}</h1>
      <p class="small muted">${esc(t("results_help"))}</p>
      <div class="grid2">${stat(r.orders, "r_orders")}${stat(r.shipped, "r_shipped")}${stat(r.delivered, "r_delivered")}${stat(r.returned_or_refused, "r_returned")}</div>
      <div class="card"><h2>${esc(t("r_rate"))}</h2><dl class="kv">
        <dt>${esc(t("r_rate_before"))}</dt><dd>${r.baseline_return_pct == null ? "—" : esc(r.baseline_return_pct + "%")}</dd>
        <dt>${esc(t("r_rate_now", { n: r.completed_deliveries }))}</dt><dd><b>${esc(rate)}</b></dd></dl></div>
      <div class="card"><h2>${esc(t("r_cancel_before"))}: ${esc(r.cancelled_by_customer_before_shipping)}</h2>
        ${r.estimated_saved_rs != null ? `<p><b>${esc(t("r_saved"))}: <span class="ltr">${esc(money(r.estimated_saved_rs))}</span></b></p>
          <p class="small muted">${esc(t("r_saved_help", { n: r.cancelled_by_customer_before_shipping, cost: r.return_cost_rs }))}</p>`
          : `<p class="small muted">${esc(t("r_saved_missing"))}</p>`}</div>
      <div class="card"><h3>${esc(t("r_links"))}</h3><p>${esc(t("r_links_line", r.links))}</p></div>
      ${r.prepaid && r.prepaid.offered ? `<div class="card"><h3>${esc(t("rp_title"))}</h3>
        <p>${esc(t("rp_line", { offered: r.prepaid.offered, paid: r.prepaid.paid, pct: (r.prepaid.conversion_pct ?? 0) + "%" }))}</p>
        <p class="small muted">${esc(t("rp_returns", { p: r.prepaid.prepaid.return_rate_pct == null ? "—" : r.prepaid.prepaid.return_rate_pct + "%",
          c: r.prepaid.cod.return_rate_pct == null ? "—" : r.prepaid.cod.return_rate_pct + "%" }))}</p></div>` : ""}
      <div class="card"><h3>${esc(t("r_first"))}</h3><p>${r.minutes_to_first_order == null ? esc(t("r_none")) : esc(t("r_minutes", { n: r.minutes_to_first_order }))}</p></div>`,
      t("results_title"), "more");
  }

  async function viewInbox() {
    const r = await api("/api/seller/inbox");
    me.counts.inbox = r.conversations.length;
    render(`<p><a href="#/more">← ${esc(t("back"))}</a></p><h1>${esc(t("inbox_title"))}</h1><p class="small muted">${esc(t("inbox_help"))}</p>
      ${r.conversations.length ? r.conversations.map((c) => `<a class="card" style="display:block;text-decoration:none;color:inherit" href="#/inbox/${c.id}">
        <b>${esc(c.customer || "—")}</b> <span class="pill ${c.mode === "human" ? "info" : "warn"}">${esc(c.mode)}</span>
        <p class="small muted" style="margin:4px 0 0">${esc(c.reason)}</p></a>`).join("") : `<div class="card center muted">${esc(t("inbox_empty"))}</div>`}`,
      t("inbox_title"), "more");
  }

  async function viewThread(id) {
    const r = await api(`/api/seller/inbox/${encodeURIComponent(id)}`);
    render(`<p><a href="#/inbox">← ${esc(t("back"))}</a></p>
      <div class="card stack" style="max-height:60vh;overflow:auto" id="msgs">${r.messages.map((m) => `<div style="text-align:${m.direction === "in" ? "start" : "end"}">
        <span class="pill ${m.direction === "in" ? "" : "brand"}" style="white-space:pre-wrap;display:inline-block;text-align:start;max-width:85%;padding:8px 12px;border-radius:12px">${esc(m.body)}</span></div>`).join("")}</div>
      ${r.mode === "human" ? `<form id="rf" class="row" style="margin-top:12px"><input id="rt" data-tp="reply_ph" maxlength="500" class="grow"><button class="btn small">${esc(t("send"))}</button></form>
        <button class="btn secondary" id="rs" style="margin-top:12px">${esc(t("resume"))}</button>` : `<button class="btn" id="to" style="margin-top:12px">${esc(t("takeover"))}</button>`}`,
      t("inbox_title"), "more");
    const m = $("#msgs"); m.scrollTop = m.scrollHeight;
    const act = (a, body) => api(`/api/seller/inbox/${id}/${a}`, { body: body || {} }).then(() => viewThread(id)).catch((e) => toast(errText(e), true));
    if ($("#to")) $("#to").onclick = (ev) => busy(ev.currentTarget, () => act("takeover"));
    if ($("#rs")) $("#rs").onclick = (ev) => busy(ev.currentTarget, () => act("resume"));
    if ($("#rf")) $("#rf").onsubmit = (ev) => { ev.preventDefault(); const text = $("#rt").value.trim(); if (text) act("reply", { text }); };
  }

  // ---------- connections: couriers, prepaid, SMS ----------
  const COURIER_NAMES = { manual: "Apna courier", sandbox: "Sandbox courier", tcs: "TCS", leopards: "Leopards", postex: "PostEx", trax: "Trax", mnp: "M&P" };
  const FIELD = { client_id: "Client ID", client_secret: "Client secret", username: "Username", password: "Password",
    account_no: "Account number", cost_center_code: "Cost center code", shipper_name: "Shipper name", pickup_address: "Pickup address",
    pickup_city: "Pickup city", pickup_mobile: "Pickup mobile", service_code: "Service code (O = overnight)", weight_kg: "Default weight (kg)",
    api_key: "API key", api_password: "API password", origin_city: "Origin city ID", shipper_phone: "Shipper phone",
    shipper_address: "Shipper address", shipper_email: "Shipper email", weight_grams: "Default weight (grams)", token: "API token",
    pickup_address_code: "Pickup address code", base_url: "API address (from M&P)", tracking_id: "Tracking ID (from M&P)",
    location_id: "Location ID", service: "Service", merchant_id: "Merchant ID", integrity_salt: "Integrity salt",
    secret_key: "Secret key", webhook_secret: "Webhook shared secret" };
  const modeLabel = (m) => t({ fake: "con_mode_fake", sandbox: "con_mode_sandbox", live: "con_mode_live" }[m] || m);
  const choice = (name, value, label, on) => `<label class="card row tight" style="margin:8px 0;font-weight:500;cursor:pointer">
      <input type="radio" name="${name}" value="${esc(value)}" ${on ? "checked" : ""} style="width:22px;min-height:22px;flex:0 0 22px"> <span class="grow">${esc(label)}</span></label>`;

  async function viewConnections() {
    const c = await api("/api/seller/connections");
    const bookable = c.couriers.filter((x) => x.saved && x.can_book);
    render(`<p><a href="#/more">← ${esc(t("back"))}</a></p><h1>${esc(t("con_title"))}</h1>
      <div class="card"><h3>${esc(t("con_booking"))}</h3>
        ${choice("bk", "manual", t("con_booking_manual"), c.courier === "manual" || c.courier === "sandbox")}
        ${bookable.map((x) => choice("bk", x.code, `${x.name} · ${modeLabel(x.saved.mode)}`, c.courier === x.code)).join("")}</div>
      <h2>${esc(t("con_couriers"))}</h2>
      ${c.couriers.map((x) => `<a class="card row" href="#/courier/${x.code}" style="text-decoration:none;color:inherit">
        <span class="grow"><b>${esc(x.name)}</b><br><span class="small muted">${esc(x.saved ? `${t("con_saved")} · ${modeLabel(x.saved.mode)}` : t("con_not_saved"))}</span>
        ${x.saved && x.saved.last_error ? `<br><span class="small" style="color:var(--bad)">${esc(t("con_last_error", { e: x.saved.last_error }))}</span>` : ""}</span>
        <span>›</span></a>`).join("")}
      <div class="card"><h3>${esc(t("con_sms"))}</h3><p class="small muted">${esc(t("con_sms_help"))}</p>
        ${c.sms.mode === "fake" ? `<p class="small notice">${esc(t("con_sms_test"))}</p>` : ""}
        <div class="btns two"><button class="btn ${c.sms.enabled ? "" : "secondary"}" data-sms="1">${esc(t("con_on"))}</button>
          <button class="btn ${c.sms.enabled ? "secondary" : ""}" data-sms="0">${esc(t("con_off"))}</button></div></div>
      <a class="card row" href="#/prepaid" style="text-decoration:none;color:inherit"><span class="grow"><b>${esc(t("con_prepaid"))}</b><br>
        <span class="small muted">${esc(c.prepaid ? t("con_prepaid_" + c.prepaid.provider) : t("con_prepaid_off"))}</span></span><span>›</span></a>`,
      t("con_title"), "more");
    view.querySelectorAll('input[name="bk"]').forEach((r) => (r.onchange = async () => {
      try { await api("/api/seller/settings", { method: "PUT", body: { courier: r.value } }); await loadMe(); toast(t("saved")); }
      catch (e) { toast(errText(e), true); route(); }
    }));
    view.querySelectorAll("[data-sms]").forEach((b) => (b.onclick = (ev) => busy(ev.currentTarget, async () => {
      try { await api("/api/seller/connections/sms", { method: "PUT", body: { enabled: b.dataset.sms === "1" } }); route(); }
      catch (e) { toast(errText(e), true); }
    })));
  }

  async function viewCourier(code) {
    const c = await api("/api/seller/connections");
    const x = c.couriers.find((k) => k.code === code);
    if (!x) return go("#/connections");
    const s = x.saved || { mode: "fake", config: {}, secrets: {} };
    const field = (f, secret) => `<label for="f_${f}">${esc(FIELD[f] || f)}${x.required_config.includes(f) ? " *" : ""}</label>
      <input id="f_${f}" data-f="${f}" data-secret="${secret ? 1 : 0}" class="ltr" ${secret ? 'type="password" autocomplete="new-password"' : ""}
        value="${secret ? "" : esc(s.config[f] ?? "")}" placeholder="${esc(secret ? s.secrets[f] || "" : "")}" maxlength="300">`;
    render(`<p><a href="#/connections">← ${esc(t("back"))}</a></p><h1>${esc(x.name)}</h1>
      ${x.can_book ? "" : `<p class="notice">${esc(t("con_cannot_book"))}</p>`}
      <form id="cf" class="card" novalidate>
        <label for="md">${esc(t("con_mode"))}</label>
        <select id="md">${x.modes.map((m) => `<option value="${m}" ${m === s.mode ? "selected" : ""} ${m === "live" && !x.live_switched_on ? "disabled" : ""}>${esc(modeLabel(m))}</option>`).join("")}</select>
        ${x.live_switched_on ? "" : `<p class="small muted">${esc(t("con_live_off"))}</p>`}
        ${x.config_fields.map((f) => field(f, false)).join("")}
        <h3 style="margin-top:16px">${esc(t("con_secret"))}</h3>
        ${x.secret_fields.map((f) => field(f, true)).join("")}
        ${x.saved ? `<p class="small muted">${esc(t("con_keep"))}</p>` : ""}
        <div class="btns"><button class="btn" id="sv">${esc(t("save"))}</button></div>
      </form>
      ${x.saved ? `<div class="card stack">
        ${x.saved.last_ok_at ? `<p class="small">✓ ${esc(t("con_last_ok", { t: ago(x.saved.last_ok_at) }))}</p>` : ""}
        ${x.saved.last_error ? `<p class="small notice bad">${esc(t("con_last_error", { e: x.saved.last_error }))}</p>` : ""}
        <button class="btn secondary" id="tst">${esc(t("con_test"))}</button>
        ${x.saved.hook_url ? `<label>${esc(t("con_hook"))}</label><div class="row"><input class="ltr grow" readonly value="${esc(x.saved.hook_url)}">
          <button class="btn small secondary" id="cph" type="button">${esc(t("copy"))}</button></div>` : ""}
        <button class="btn danger" id="rm">${esc(t("con_remove"))}</button></div>` : ""}
      <details class="card"><summary>${esc(t("con_source"))}</summary><p class="small">${esc(x.source)}</p>
        <h4>${esc(t("con_unverified"))}</h4><ul class="reasons">${x.unverified.map((u) => `<li>${esc(u)}</li>`).join("")}</ul></details>`,
      x.name, "more");
    $("#cf").onsubmit = (ev) => {
      ev.preventDefault();
      busy($("#sv"), async () => {
        const body = { mode: $("#md").value, config: {}, secrets: {} };
        view.querySelectorAll("[data-f]").forEach((i) => {
          const v = i.value.trim();
          if (i.dataset.secret === "1") { if (v) body.secrets[i.dataset.f] = v; } else if (v) body.config[i.dataset.f] = v;
        });
        try { await api(`/api/seller/connections/courier/${code}`, { method: "PUT", body }); toast(t("saved")); route(); }
        catch (e) { toast(errText(e), true); }
      });
    };
    if ($("#tst")) $("#tst").onclick = (ev) => busy(ev.currentTarget, async () => {
      try { await api(`/api/seller/connections/courier/${code}/test`, { body: {} }); toast(t("con_test_ok")); route(); }
      catch (e) { toast(errText(e), true); route(); }
    });
    if ($("#cph")) $("#cph").onclick = () => copy(x.saved.hook_url);
    if ($("#rm")) $("#rm").onclick = (ev) => {
      if (!window.confirm(t("con_remove_q"))) return;
      busy(ev.currentTarget, async () => { await api(`/api/seller/connections/courier/${code}`, { method: "DELETE" }); await loadMe(); go("#/connections"); });
    };
  }

  async function viewPrepaid() {
    const c = await api("/api/seller/connections");
    const p = c.prepaid || { provider: null, mode: "fake", config: {}, secrets: {} };
    const SECRETS = { jazzcash: ["merchant_id", "password", "integrity_salt"], safepay: ["api_key", "secret_key", "webhook_secret"] };
    render(`<p><a href="#/connections">← ${esc(t("back"))}</a></p><h1>${esc(t("con_prepaid"))}</h1>
      <p class="small muted">${esc(t("con_prepaid_help"))}</p>
      <form id="pf" novalidate>
        ${choice("pv", "", t("con_prepaid_off"), !p.provider)}${choice("pv", "manual", t("con_prepaid_manual"), p.provider === "manual")}
        ${choice("pv", "jazzcash", t("con_prepaid_jazzcash"), p.provider === "jazzcash")}${choice("pv", "safepay", t("con_prepaid_safepay"), p.provider === "safepay")}
        <div class="card" id="pm"></div>
        <div class="btns"><button class="btn" id="psv">${esc(t("save"))}</button></div></form>`, t("con_prepaid"), "more");
    const box = $("#pm");
    const draw = () => {
      const v = view.querySelector('input[name="pv"]:checked').value;
      box.classList.toggle("hidden", !v);
      if (v === "manual") {
        box.innerHTML = `<label for="ins">${esc(t("con_instructions"))}</label><textarea id="ins" maxlength="400" style="min-height:90px">${esc(p.config.instructions || "")}</textarea>`;
      } else if (v) {
        box.innerHTML = `<label for="pmd">${esc(t("con_mode"))}</label><select id="pmd">${["fake", "sandbox", "live"].map((m) =>
          `<option value="${m}" ${m === p.mode ? "selected" : ""}>${esc(modeLabel(m))}</option>`).join("")}</select>
          <h3 style="margin-top:16px">${esc(t("con_secret"))}</h3>${SECRETS[v].map((f) => `<label>${esc(FIELD[f])}</label>
          <input data-ps="${f}" type="password" class="ltr" autocomplete="new-password" placeholder="${esc(p.provider === v ? p.secrets[f] || "" : "")}">`).join("")}
          ${p.provider === v ? `<p class="small muted">${esc(t("con_keep"))}</p>` : ""}`;
      }
    };
    view.querySelectorAll('input[name="pv"]').forEach((r) => (r.onchange = draw));
    draw();
    $("#pf").onsubmit = (ev) => {
      ev.preventDefault();
      busy($("#psv"), async () => {
        const provider = view.querySelector('input[name="pv"]:checked').value || null;
        const body = { provider, mode: $("#pmd") ? $("#pmd").value : "fake", instructions: $("#ins") ? $("#ins").value.trim() : "", secrets: {} };
        view.querySelectorAll("[data-ps]").forEach((i) => { if (i.value.trim()) body.secrets[i.dataset.ps] = i.value.trim(); });
        try { await api("/api/seller/connections/prepaid", { method: "PUT", body }); toast(t("saved")); go("#/connections"); }
        catch (e) { toast(errText(e), true); }
      });
    };
  }

  // ---------- sheets and CSV ----------
  async function viewSync() {
    const c = await api("/api/seller/connections");
    const sh = c.sheets;
    const link = sh.spreadsheet_id ? `https://docs.google.com/spreadsheets/d/${sh.spreadsheet_id}/edit` : "";
    render(`<p><a href="#/more">← ${esc(t("back"))}</a></p><h1>${esc(t("sync_title"))}</h1>
      <div class="card stack"><h2>${esc(t("sync_csv"))}</h2>
        <div class="btns two"><a class="btn secondary" href="/api/seller/export/products.csv">⬇ ${esc(t("sync_export_products"))}</a>
          <a class="btn secondary" href="/api/seller/export/orders.csv">⬇ ${esc(t("sync_export_orders"))}</a></div>
        <label>${esc(t("sync_import_products"))}</label><input type="file" accept=".csv,text/csv" data-imp="products">
        <label>${esc(t("sync_import_orders"))}</label><input type="file" accept=".csv,text/csv" data-imp="orders">
        <div id="pv"></div></div>
      <div class="card stack"><h2>${esc(t("sync_sheet"))}</h2>
        ${sh.mode === "fake" ? `<p class="small notice">${esc(t("sync_test"))}</p>` : ""}
        <p class="small">${esc(t("sync_sheet_help"))}</p>
        ${sh.service_email ? `<div class="row"><input class="ltr grow" readonly value="${esc(sh.service_email)}"><button class="btn small secondary" id="cpe" type="button">${esc(t("copy"))}</button></div>` : ""}
        <label for="sl">${esc(t("sync_link"))}</label><input id="sl" class="ltr" value="${esc(link)}" placeholder="https://docs.google.com/spreadsheets/d/...">
        <div class="btns two"><button class="btn secondary" id="ssv">${esc(t("save"))}</button>
          <button class="btn" id="snow" ${sh.connected ? "" : "disabled"}>🔄 ${esc(t("sync_now"))}</button></div>
        ${sh.last_sync ? `<p class="small muted">${esc(t("sync_last", { t: ago(sh.last_sync) }))}</p>` : ""}
        ${sh.last_error ? `<p class="small notice bad">${esc(sh.last_error)}</p>` : ""}
        <p class="small muted">${esc(t("sync_orders_help"))}</p><div id="sr"></div></div>`, t("sync_title"), "more");
    if ($("#cpe")) $("#cpe").onclick = () => copy(sh.service_email);
    view.querySelectorAll("[data-imp]").forEach((input) => (input.onchange = async () => {
      const file = input.files[0];
      if (!file) return;
      const kind = input.dataset.imp;
      const text = await file.text();
      try {
        const r = await api(`/api/seller/import/${kind}`, { raw: new Blob([text], { type: "text/csv" }), type: "text/csv" });
        const pl = r.plan;
        $("#pv").innerHTML = `<p class="notice">${esc(t("sync_preview", { c: pl.create.length, u: pl.update.length, e: pl.errors.length }))}</p>
          ${pl.errors.length ? `<ul class="reasons small">${pl.errors.slice(0, 20).map((e) => `<li>#${esc(e.line)} ${esc(t("e_" + e.error) !== "e_" + e.error ? t("e_" + e.error) : e.error)}</li>`).join("")}</ul>` : ""}
          ${pl.create.length || pl.update.length ? `<button class="btn" id="apl">${esc(t("sync_apply"))}</button>` : ""}`;
        if ($("#apl")) $("#apl").onclick = (ev) => busy(ev.currentTarget, async () => {
          try {
            const done = await api(`/api/seller/import/${kind}?apply=true`, { raw: new Blob([text], { type: "text/csv" }), type: "text/csv" });
            const a = done.applied;
            toast(t("sync_done", { c: Array.isArray(a.created) ? a.created.length : a.created, u: a.updated }));
            $("#pv").innerHTML = ""; input.value = "";
          } catch (e) { toast(errText(e), true); }
        });
      } catch (e) { toast(errText(e), true); }
    }));
    $("#ssv").onclick = (ev) => busy(ev.currentTarget, async () => {
      try { await api("/api/seller/connections/sheets", { method: "PUT", body: { url: $("#sl").value.trim() } }); toast(t("saved")); route(); }
      catch (e) { toast(errText(e), true); }
    });
    $("#snow").onclick = (ev) => busy(ev.currentTarget, async () => {
      try {
        const r = await api("/api/seller/sync/sheets", { body: {} });
        toast(t("sync_done", { c: r.products.created + r.orders.created.length, u: r.products.updated + r.orders.updated }));
        $("#sr").innerHTML = r.conflicts.length ? `<p class="small notice warn">${esc(t("sync_conflicts", { n: r.conflicts.length }))}</p>` : "";
      } catch (e) { toast(errText(e), true); route(); }
    });
  }

  function viewHelp() {
    render(`<p><a href="#/more">← ${esc(t("back"))}</a></p><h1>${esc(t("help_title"))}</h1>
      <div class="card"><ol class="steps">${["help_1", "help_2", "help_3", "help_4"].map((k) => `<li>${esc(t(k))}</li>`).join("")}</ol></div>`, t("help_title"), "more");
  }

  // ---------- start ----------
  window.I18N.init("roman");
  route();
})();
