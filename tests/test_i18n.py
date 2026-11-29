"""Every page has each of its strings in Roman Urdu, Urdu and English.

Runs the real JavaScript in Node (already needed for the test database): it loads
web/static/i18n.js, then each page's I18N.extend(...) block, and compares keys."""
import json
import shutil
import subprocess
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent

CHECK = r"""
const fs = require("fs"), vm = require("vm"), path = require("path");
const root = process.argv[1];
const LANGS = ["roman", "ur", "en"];
const problems = [];

function sandbox() {
  const store = {};
  const c = {
    localStorage: { getItem: (k) => (k in store ? store[k] : null), setItem: (k, v) => { store[k] = String(v); } },
    location: { search: "", pathname: "/" }, URLSearchParams,
    document: { documentElement: {}, querySelectorAll: () => [], querySelector: () => null },
  };
  c.window = c;
  vm.createContext(c);
  vm.runInContext(fs.readFileSync(path.join(root, "web/static/i18n.js"), "utf8"), c);
  return c;
}

function compare(where, tables) {
  const base = Object.keys(tables.roman || {});
  for (const l of LANGS) {
    if (!tables[l]) { problems.push(`${where}: no ${l} strings`); continue; }
    const keys = new Set(Object.keys(tables[l]));
    const missing = base.filter((k) => !keys.has(k));
    const extra = [...keys].filter((k) => !base.includes(k));
    if (missing.length) problems.push(`${where} ${l} missing: ${missing.join(", ")}`);
    if (extra.length) problems.push(`${where} ${l} extra: ${extra.join(", ")}`);
    for (const k of keys) if (!String(tables[l][k]).trim()) problems.push(`${where} ${l}.${k} is empty`);
  }
}

// Shared strings and risk reasons.
const shared = sandbox().I18N.tables();
compare("i18n.js", shared.S);
for (const [text, by] of Object.entries(shared.REASONS))
  for (const l of LANGS) if (!by[l]) problems.push(`risk reason "${text}" has no ${l}`);

// Each page's own strings: run its script until the I18N.extend call, capture the argument.
const pages = {
  "web/static/shop.js": (src) => [src],
  "web/static/i18n_more.js": (src) => [src],
  "web/confirm.html": scripts, "web/landing.html": scripts, "web/chat.html": scripts,
  "web/track.html": scripts, "web/paid.html": scripts,
};
function scripts(html) {
  return [...html.matchAll(/<script>([\s\S]*?)<\/script>/g)].map((m) => m[1]).filter((s) => s.includes("I18N.extend("));
}
for (const [file, pick] of Object.entries(pages)) {
  const blocks = pick(fs.readFileSync(path.join(root, file), "utf8"));
  if (!blocks.length) { problems.push(`${file}: no I18N.extend block`); continue; }
  for (const block of blocks) {
    const c = sandbox();
    let captured = null;
    c.I18N.extend = (more) => { captured = more; throw new Error("STOP"); };
    try { vm.runInContext(block, c); } catch (e) { if (e.message !== "STOP") problems.push(`${file}: ${e.message}`); }
    if (captured) compare(file, captured); else problems.push(`${file}: extend was not called`);
  }
}
console.log(JSON.stringify(problems));
"""


@unittest.skipUnless(shutil.which("node"), "Node.js is needed to run the page scripts")
class TranslationTests(unittest.TestCase):
    def test_every_string_exists_in_all_three_languages(self):
        out = subprocess.run(["node", "-e", CHECK, str(ROOT)], capture_output=True, text=True,
                             encoding="utf-8", timeout=60)
        self.assertEqual(out.returncode, 0, out.stderr)
        self.assertEqual(json.loads(out.stdout), [])

    def test_no_page_keeps_the_old_two_way_toggle(self):
        for path in list((ROOT / "web").glob("*.html")) + list((ROOT / "web" / "static").glob("*.js")):
            text = path.read_text(encoding="utf-8")
            self.assertNotIn("I18N.toggle", text, path.name)
            self.assertNotIn("lang_switch", text, path.name)


if __name__ == "__main__":
    unittest.main()
