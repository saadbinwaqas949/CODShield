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
  $("#lang").addEventListener("click", async () => {
    window.I18N.toggle();
    $("#lang").textContent = t("lang_switch");
    if (me) api("/api/seller/settings", { method: "PUT", body: { language: window.I18N.lang } }).catch(() => {});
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
      $("#lang").textContent = t("lang_switch");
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

  function orderCard(o) {
    const risk = o.risk_level ? `<span class="pill ${RISK_PILL[o.risk_level]}">${esc(t("r_" + o.risk_level))}</span>` : "";
    const reasons = (o.risk_level && o.risk_level !== "low" && o.reasons.length)
      ? `<details><summary class="small">${esc(t("why"))}</summary><ul class="reasons">${o.reasons.map((r) => `<li>${esc(window.I18N.reason(r))}</li>`).join("")}</ul></details>` : "";
    return `<article class="card order r-${esc(o.risk_level || "none")}">
      <div class="head"><a href="#/order/${o.id}"><b>${esc(o.customer_name || "—")}</b></a><span class="amt ltr">${esc(money(o.total))}</span></div>
      <div class="items">${itemsLine(o.items)}</div>
      <div class="small muted">${esc([o.area, o.city].filter(Boolean).join("، ") || o.address)} · ${esc(ago(o.created_at))} · ${esc(t("src_" + o.source))}</div>
      <div class="row tight" style="margin-top:6px;gap:6px;flex-wrap:wrap"><span class="pill ${STATUS_PILL[o.status] || ""}">${esc(t("s_" + o.status))}</span>${risk}</div>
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
      <div class="grid2"><div><label for="cn">${esc(t("courier_name"))}</label><input id="cn" maxlength="60" placeholder="TCS / Leopards / M&P" value="${esc(localStorage.getItem("cs_courier") || "")}"></div>
      <div><label for="tn">${esc(t("tracking_no"))}</label><input id="tn" maxlength="60" class="ltr"></div></div>` : ""}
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
      ${o.delivery ? `<div class="card"><dl class="kv"><dt>${esc(t("courier"))}</dt><dd>${esc(o.delivery.courier)}</dd>
        ${o.delivery.tracking_no ? `<dt>${esc(t("tracking"))}</dt><dd class="ltr">${esc(o.delivery.tracking_no)}</dd>` : ""}</dl></div>` : ""}
      <div class="card"><h3>${esc(t("history"))}</h3><ul class="reasons">${hist}</ul></div>`, `#${o.ref}`, "orders");
    bindOrderActions(view);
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
          <div class="btns two"><button type="button" class="btn ${window.I18N.lang === "ur" ? "" : "secondary"}" data-l="ur">اردو</button>
          <button type="button" class="btn ${window.I18N.lang === "roman" ? "" : "secondary"}" data-l="roman">Roman Urdu</button></div></div>
        <div class="card"><h3>${esc(t("confirm_method"))}</h3>
          ${radio("cm", "link", "cm_link", me.confirm_method === "link")}${radio("cm", "none", "cm_none", me.confirm_method === "none")}
          ${radio("cm", "call", "cm_call", me.confirm_method === "call")}</div>
        <div class="card"><h3>${esc(t("courier_setting"))}</h3>
          ${radio("co", "manual", "co_manual", me.courier !== "postex")}${radio("co", "postex", "co_postex", me.courier === "postex")}</div>
        <div class="card"><label for="bl">${esc(t("baseline"))}</label><input id="bl" inputmode="numeric" value="${esc(me.baseline_return_pct ?? "")}" placeholder="25">
          <label for="rc">${esc(t("return_cost"))}</label><input id="rc" inputmode="numeric" value="${esc(me.return_cost_rs ?? "")}" placeholder="400">
          <p class="small muted">${esc(t("baseline_help"))}</p></div>
        <button class="btn" id="ss">${esc(t("save"))}</button>
      </form>`, t("settings_title"), "more");
    view.querySelectorAll("[data-l]").forEach((b) => (b.onclick = () => { window.I18N.apply(b.dataset.l); $("#lang").textContent = t("lang_switch"); viewSettings(); }));
    $("#sf").onsubmit = (ev) => {
      ev.preventDefault();
      busy($("#ss"), async () => {
        const num = (v) => (v.trim() === "" ? null : Number(v));
        const body = { shop_name: $("#sn").value.trim(), language: window.I18N.lang,
          confirm_method: view.querySelector('input[name="cm"]:checked').value,
          courier: view.querySelector('input[name="co"]:checked').value,
          baseline_return_pct: num($("#bl").value), return_cost_rs: num($("#rc").value) };
        try { await api("/api/seller/settings", { method: "PUT", body }); await loadMe(); toast(t("saved")); go("#/more"); }
        catch (e) { toast(errText(e), true); }
      });
    };
  }

  async function viewUsage() {
    const u = await api("/api/seller/usage");
    const p = u.plan, m = u.month;
    render(`<p><a href="#/more">← ${esc(t("back"))}</a></p><h1>${esc(t("usage_title"))}</h1>
      <div class="card"><ul class="reasons" style="color:var(--ink);font-size:1rem">
        <li>${esc(t("plan_line1", { free: p.free_orders }))}</li><li>${esc(t("plan_line2", { price: p.price_per_order }))}</li>
        <li>${esc(t("plan_line3", { cap: p.monthly_cap.toLocaleString("en-PK") }))}</li><li>${esc(t("plan_line4"))}</li></ul></div>
      <div class="card"><h2>${esc(t("this_month"))}</h2><div class="grid2">
        <div class="stat"><b>${m.shipped}</b><span class="small muted">${esc(t("shipped_n"))}</span></div>
        <div class="stat"><b>${m.free_left}</b><span class="small muted">${esc(t("free_left"))}</span></div></div>
        <hr><p class="row"><b>${esc(t("bill"))}</b><b class="ltr" style="text-align:end">${esc(money(m.bill_rs))}</b></p>
        <p class="notice small">${esc(t("no_payment_yet"))}</p></div>
      ${u.history.length ? `<div class="card"><h3>${esc(t("history_months"))}</h3>${u.history.map((h) =>
        `<p class="row"><span class="ltr">${esc(h.month)}</span><span>${h.shipped}</span><span class="ltr" style="text-align:end">${esc(money(h.bill_rs))}</span></p>`).join("")}</div>` : ""}`,
      t("usage_title"), "more");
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

  function viewHelp() {
    render(`<p><a href="#/more">← ${esc(t("back"))}</a></p><h1>${esc(t("help_title"))}</h1>
      <div class="card"><ol class="steps">${["help_1", "help_2", "help_3", "help_4"].map((k) => `<li>${esc(t(k))}</li>`).join("")}</ol></div>`, t("help_title"), "more");
  }

  // ---------- start ----------
  window.I18N.init("roman");
  $("#lang").textContent = t("lang_switch");
  route();
})();
