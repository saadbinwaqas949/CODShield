/* Customer order page for one shop: pick items, give name/phone/address, read back, confirm. */
(function () {
  window.I18N.extend({
    roman: {
      sh_cart: "{n} cheezein · {total} — Aage barhein", sh_pick: "Cheez chunein", sh_details: "Aap ki maloomat",
      sh_name: "Aap ka naam", sh_phone: "Mobile number", sh_address: "Poora pata (ghar number, gali, ilaqa, shehar)",
      sh_review: "Order dekhein", sh_readback: "Apna order check karein", sh_cod: "Parcel milne par cash dein (cash on delivery).",
      sh_confirm: "Haan, order pakka karein", sh_edit: "Badalna hai", sh_done: "Shukriya! Order mil gaya",
      sh_done_sub: "Order number {ref}. Dukaan aap se jald rabta karegi. Zaroorat ho to WhatsApp par tasdeeq ka link aa sakta hai.",
      sh_none: "Is dukaan ne abhi koi cheez nahi lagayi.", sh_out: "Stock khatam", sh_price_changed: "Qeemat badal gayi hai. Nayi qeemat dekh kar dobara pakka karein.",
      sh_not_found: "Yeh dukaan nahi mili.", sh_privacy: "Aap ka number sirf is dukaan ko order ke liye dikhaya jata hai.",
      sh_chat: "Sawal hai? AI se poochein",
    },
    ur: {
      sh_cart: "{n} چیزیں · {total} — آگے بڑھیں", sh_pick: "چیز چنیں", sh_details: "آپ کی معلومات",
      sh_name: "آپ کا نام", sh_phone: "موبائل نمبر", sh_address: "پورا پتہ (گھر نمبر، گلی، علاقہ، شہر)",
      sh_review: "آرڈر دیکھیں", sh_readback: "اپنا آرڈر چیک کریں", sh_cod: "پارسل ملنے پر نقد ادائیگی کریں (کیش آن ڈیلیوری)۔",
      sh_confirm: "ہاں، آرڈر پکا کریں", sh_edit: "بدلنا ہے", sh_done: "شکریہ! آرڈر مل گیا",
      sh_done_sub: "آرڈر نمبر {ref}۔ دکان آپ سے جلد رابطہ کرے گی۔ ضرورت ہو تو واٹس ایپ پر تصدیقی لنک آ سکتا ہے۔",
      sh_none: "اس دکان نے ابھی کوئی چیز نہیں لگائی۔", sh_out: "اسٹاک ختم", sh_price_changed: "قیمت بدل گئی ہے۔ نئی قیمت دیکھ کر دوبارہ پکا کریں۔",
      sh_not_found: "یہ دکان نہیں ملی۔", sh_privacy: "آپ کا نمبر صرف اس دکان کو آرڈر کے لیے دکھایا جاتا ہے۔",
      sh_chat: "سوال ہے؟ AI سے پوچھیں",
    },
    en: {
      sh_cart: "{n} items · {total} — Continue", sh_pick: "Choose items", sh_details: "Your details",
      sh_name: "Your name", sh_phone: "Mobile number", sh_address: "Full address (house number, street, area, city)",
      sh_review: "Review order", sh_readback: "Check your order", sh_cod: "Pay cash when the parcel arrives (cash on delivery).",
      sh_confirm: "Yes, place my order", sh_edit: "Change something", sh_done: "Thank you! We got your order",
      sh_done_sub: "Order number {ref}. The shop will contact you soon. You may get a confirmation link on WhatsApp.",
      sh_none: "This shop hasn't added any items yet.", sh_out: "Out of stock", sh_price_changed: "The price has changed. Check the new price and confirm again.",
      sh_not_found: "Shop not found.", sh_privacy: "Your number is shown only to this shop, for this order.",
      sh_chat: "Have a question? Ask the AI",
    },
  });
  const { esc, api, errText, money, toast, busy, pname } = window.U;
  const t = (...a) => window.I18N.t(...a);
  const $ = (s) => document.querySelector(s);
  const slug = decodeURIComponent(location.pathname.split("/")[2] || "");
  const view = $("#view"), bar = $("#bar"), next = $("#next");
  let shop = null, cart = {}, quote = null, step = "pick";
  const form = { name: localStorage.getItem("cs_c_name") || "", phone: localStorage.getItem("cs_c_phone") || "", address: localStorage.getItem("cs_c_addr") || "" };

  window.I18N.picker($("#lang"), () => draw());

  const items = () => Object.entries(cart).filter(([, q]) => q > 0).map(([product_id, qty]) => ({ product_id, qty }));
  const count = () => items().reduce((s, i) => s + i.qty, 0);
  const total = () => items().reduce((s, i) => s + Number(shop.products.find((p) => p.id === i.product_id).price) * i.qty, 0);

  function draw() {
    window.I18N.apply(window.I18N.lang);
    $("#title").textContent = shop ? shop.shop_name : "";
    document.title = shop ? shop.shop_name : "Order";
    if (step === "pick") return drawPick();
    if (step === "details") return drawDetails();
    if (step === "review") return drawReview();
  }

  function drawPick() {
    if (!shop.products.length) { view.innerHTML = `<div class="card center muted">${esc(t("sh_none"))}</div>`; bar.classList.add("hidden"); return; }
    view.innerHTML = `<div class="grid">${shop.products.map((p) => `<div class="card p">
        ${p.image ? `<img src="${esc(p.image)}" alt="" loading="lazy">` : ""}
        <div class="nm">${esc(pname(p))}</div><div class="ltr"><b>${esc(money(p.price))}</b></div>
        ${p.description ? `<div class="small muted">${esc(p.description.slice(0, 120))}</div>` : ""}
        ${p.in_stock ? `<div class="qty"><button type="button" data-q="-1" data-id="${p.id}" aria-label="-">−</button><span>${cart[p.id] || 0}</span><button type="button" data-q="1" data-id="${p.id}" aria-label="+">+</button></div>`
          : `<span class="pill bad">${esc(t("sh_out"))}</span>`}</div>`).join("")}</div>
      <p class="center" style="margin-top:16px"><a href="/s/${encodeURIComponent(slug)}/chat">💬 ${esc(t("sh_chat"))}</a></p>`;
    view.querySelectorAll("[data-q]").forEach((b) => (b.onclick = () => {
      const id = b.dataset.id; cart[id] = Math.max(0, Math.min(20, (cart[id] || 0) + Number(b.dataset.q))); drawPick();
    }));
    bar.classList.toggle("hidden", !count());
    next.textContent = t("sh_cart", { n: count(), total: money(total()) });
    next.onclick = () => { step = "details"; draw(); };
  }

  function drawDetails() {
    bar.classList.add("hidden");
    view.innerHTML = `<p><a href="#" id="bk">← ${esc(t("back"))}</a></p><form class="card" id="f" novalidate>
      <h2>${esc(t("sh_details"))}</h2>
      <label for="n">${esc(t("sh_name"))}</label><input id="n" autocomplete="name" value="${esc(form.name)}" maxlength="120">
      <label for="ph">${esc(t("sh_phone"))}</label><input id="ph" type="tel" inputmode="tel" autocomplete="tel" placeholder="0300 1234567" value="${esc(form.phone)}">
      <label for="a">${esc(t("sh_address"))}</label><textarea id="a" autocomplete="street-address" style="min-height:100px" maxlength="400">${esc(form.address)}</textarea>
      <input id="website" name="website" tabindex="-1" autocomplete="off" class="hidden" aria-hidden="true">
      <p class="small muted">${esc(t("sh_privacy"))}</p>
      <p class="notice bad hidden" id="err"></p>
      <button class="btn" id="go">${esc(t("sh_review"))}</button></form>`;
    $("#bk").onclick = (e) => { e.preventDefault(); step = "pick"; draw(); };
    $("#f").onsubmit = (e) => {
      e.preventDefault();
      form.name = $("#n").value.trim(); form.phone = $("#ph").value.trim(); form.address = $("#a").value.trim();
      busy($("#go"), async () => {
        try { quote = await api(`/api/shop/${encodeURIComponent(slug)}/quote`, { body: { items: items() } }); step = "review"; draw(); }
        catch (err) { showErr(err); }
      });
    };
  }

  function drawReview(note) {
    view.innerHTML = `<div class="card stack"><h2>${esc(t("sh_readback"))}</h2>
      ${note ? `<p class="notice warn">${esc(note)}</p>` : ""}
      ${quote.lines.map((l) => `<div class="row"><span class="grow"><bdi>${esc(l.qty)} × ${esc(pname(l))}</bdi></span><span class="ltr" style="flex:0 0 auto">${esc(money(l.line_total))}</span></div>`).join("")}
      <hr><div class="row"><b class="grow">${esc(t("total"))}</b><b class="ltr" style="flex:0 0 auto">${esc(money(quote.total))}</b></div>
      <p class="small">${esc(t("sh_cod"))}</p>
      <dl class="kv"><dt>${esc(t("sh_name"))}</dt><dd>${esc(form.name)}</dd><dt>${esc(t("sh_phone"))}</dt><dd class="ltr">${esc(form.phone)}</dd>
        <dt>${esc(t("address"))}</dt><dd>${esc(form.address)}</dd></dl>
      <p class="notice bad hidden" id="err"></p>
      <button class="btn" id="ok">${esc(t("sh_confirm"))}</button><button class="btn secondary" id="ed">${esc(t("sh_edit"))}</button></div>`;
    $("#ed").onclick = () => { step = "details"; draw(); };
    $("#ok").onclick = (e) => busy(e.currentTarget, async () => {
      try {
        const r = await api(`/api/shop/${encodeURIComponent(slug)}/order`, { body: { items: items(), customer_name: form.name,
          phone: form.phone, address: form.address, expected_total: quote.total, website: $("#website") ? $("#website").value : "" } });
        localStorage.setItem("cs_c_name", form.name); localStorage.setItem("cs_c_phone", form.phone); localStorage.setItem("cs_c_addr", form.address);
        cart = {};
        view.innerHTML = `<div class="card stack center"><div style="font-size:3rem">✅</div><h1>${esc(t("sh_done"))}</h1>
          <p>${esc(t("sh_done_sub", { ref: r.ref }))}</p><p class="ltr"><b>${esc(money(r.total))}</b></p></div>`;
      } catch (err) {
        if (err.code === "price_changed" && err.detail.quote) { quote = err.detail.quote; return drawReview(t("sh_price_changed")); }
        showErr(err);
      }
    });
  }

  function showErr(e) { const el = $("#err"); if (el) { el.textContent = errText(e); el.classList.remove("hidden"); } else toast(errText(e), true); }

  (async function start() {
    try {
      shop = await api(`/api/shop/${encodeURIComponent(slug)}`);
      window.I18N.init(shop.language);
      draw();
    } catch (e) {
      window.I18N.init("roman");
      view.innerHTML = `<div class="card center">${esc(e.status === 404 ? t("sh_not_found") : errText(e))}</div>`;
    }
  })();
})();
