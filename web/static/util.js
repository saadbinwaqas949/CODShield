/* Small helpers shared by every page. Everything put into HTML goes through esc(). */
(function () {
  const t = (...a) => window.I18N.t(...a);

  function esc(v) {
    return String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
  }

  class ApiError extends Error {
    constructor(status, detail) { super(typeof detail === "string" ? detail : (detail && detail.code) || String(status)); this.status = status; this.detail = detail; }
    get code() { return typeof this.detail === "string" ? this.detail : (this.detail && this.detail.code) || ""; }
  }

  async function api(path, opts = {}) {
    const init = { method: opts.method || (opts.body !== undefined || opts.raw ? "POST" : "GET"), headers: {}, credentials: "same-origin" };
    if (opts.raw) { init.body = opts.raw; init.headers["Content-Type"] = opts.type || opts.raw.type || "application/octet-stream"; }
    else if (opts.body !== undefined) { init.body = JSON.stringify(opts.body); init.headers["Content-Type"] = "application/json"; }
    if (opts.headers) Object.assign(init.headers, opts.headers);
    let res;
    try { res = await fetch(path, init); } catch (e) { throw new ApiError(0, "network"); }
    let data = null;
    try { data = await res.json(); } catch (e) { data = null; }
    if (!res.ok) {
      let detail = data && data.detail;
      if (Array.isArray(detail)) detail = "validation";
      throw new ApiError(res.status, detail || String(res.status));
    }
    return data;
  }

  function errText(e) {
    if (!(e instanceof ApiError)) return t("error");
    if (e.status === 0) return t("network");
    const code = e.code;
    if (code === "out_of_stock" && e.detail.items) {
      return t("e_out_of_stock", { list: e.detail.items.map((i) => (window.I18N.lang === "ur" && i.name_ur) || i.name).join("، ") });
    }
    const key = "e_" + code;
    const s = t(key);
    const reason = e.detail && typeof e.detail === "object" && e.detail.reason ? ` (${e.detail.reason})` : "";
    if (s !== key) return s + reason;
    const k2 = t(code);
    return k2 !== code ? k2 : t("error");
  }

  function money(v) {
    const n = Number(v);
    if (!isFinite(n)) return "";
    return "Rs " + n.toLocaleString("en-PK", { maximumFractionDigits: 0 });
  }

  let toastTimer;
  function toast(msg, bad) {
    let el = document.getElementById("toast");
    if (!el) { el = document.createElement("div"); el.id = "toast"; el.setAttribute("role", "status"); document.body.appendChild(el); }
    el.className = "toast" + (bad ? " bad" : "");
    el.textContent = msg;
    el.hidden = false;
    clearTimeout(toastTimer);
    toastTimer = setTimeout(() => { el.hidden = true; }, 3200);
  }

  function ago(iso) {
    const mins = Math.max(0, Math.round((Date.now() - new Date(iso).getTime()) / 60000));
    if (mins < 60) return t("ago_min", { n: mins });
    const hrs = Math.round(mins / 60);
    if (hrs < 48) return t("ago_hr", { n: hrs });
    return t("ago_day", { n: Math.round(hrs / 24) });
  }

  async function copy(text) {
    try { await navigator.clipboard.writeText(text); }
    catch (e) {
      const ta = document.createElement("textarea"); ta.value = text; document.body.appendChild(ta); ta.select();
      try { document.execCommand("copy"); } finally { ta.remove(); }
    }
    toast(t("copied"));
  }

  // Busy state for a button while a request runs.
  async function busy(btn, fn) {
    if (!btn || btn.disabled) return;
    const old = btn.innerHTML;
    btn.disabled = true;
    btn.innerHTML = '<span class="spin"></span>';
    try { return await fn(); }
    finally { btn.disabled = false; btn.innerHTML = old; }
  }

  // Shrink photos on the phone before upload (faster on slow networks, smaller database).
  function shrinkImage(file, maxSide = 1000, quality = 0.8) {
    return new Promise((resolve) => {
      if (!file.type.startsWith("image/")) return resolve(file);
      const img = new Image();
      const url = URL.createObjectURL(file);
      img.onload = () => {
        const scale = Math.min(1, maxSide / Math.max(img.width, img.height));
        const c = document.createElement("canvas");
        c.width = Math.round(img.width * scale); c.height = Math.round(img.height * scale);
        c.getContext("2d").drawImage(img, 0, 0, c.width, c.height);
        URL.revokeObjectURL(url);
        c.toBlob((b) => resolve(b || file), "image/jpeg", quality);
      };
      img.onerror = () => { URL.revokeObjectURL(url); resolve(file); };
      img.src = url;
    });
  }

  function pname(p) { return (window.I18N.lang === "ur" && p.name_ur) || p.name; }

  window.U = { esc, api, ApiError, errText, money, toast, ago, copy, busy, shrinkImage, pname };
})();
