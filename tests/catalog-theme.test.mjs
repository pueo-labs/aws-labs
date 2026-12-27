import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import test from "node:test";

const key = "aws-labs-theme";
const choices = ["system", "light", "dark"];
import { createRequire } from "node:module";
const require = createRequire(import.meta.url);

async function page({ stored, search = "", blocked, dark = false } = {}) {
  const listeners = {};
  const listen = (name, callback) => { listeners[name] = callback; };
  const root = { dataset: {} };
  const media = { matches: dark, addEventListener: listen };
  const buttons = choices.map(themeChoice => ({
    dataset: { themeChoice },
    addEventListener(event, fn) { assert.equal(event, "click"); this.click = fn; },
    setAttribute(name, value) { assert.equal(name, "aria-pressed"); this.pressed = value; },
    classList: {
      toggle(name, value) { assert.equal(name, "active"); this.active = value; }
    }
  }));
  const writes = [];
  const storage = {
    getItem(k) {
      assert.equal(k, key);
      if (blocked === "read") throw new Error("storage disabled");
      return stored;
    },
    setItem(k, value) {
      assert.equal(k, key);
      if (blocked) throw new Error("storage disabled");
      stored = value;
      writes.push(value);
    }
  };
  let ready = false;
  Object.defineProperty(globalThis, "localStorage", { configurable: true, value: storage });
  Object.assign(globalThis, {
    window: { matchMedia: () => media, addEventListener: listen },
    document: {
      documentElement: root,
      addEventListener: listen,
      querySelectorAll(selector) {
        assert.equal(selector, "[data-theme-choice]");
        return ready ? buttons : [];
      }
    },
    location: { search }
  });
  const path = require.resolve("../catalog/theme.js");
  delete require.cache[path];
  require(path);
  const firstPaint = root.dataset.theme;
  ready = true;
  listeners.DOMContentLoaded();
  return {
    writes, firstPaint,
    choose(value) { buttons[choices.indexOf(value)].click(); },
    os(value) { media.matches = value; listeners.change(); },
    external(value, eventKey = key) { stored = value; listeners.storage({ key: eventKey }); },
    resume(value) { stored = value; listeners.pageshow({ persisted: true }); },
    expect(theme, pref) {
      assert.equal(root.dataset.theme, theme);
      for (const b of buttons) {
        const selected = b.dataset.themeChoice === pref;
        assert.equal(b.pressed, String(selected));
        assert.equal(b.classList.active, selected);
      }
    }
  };
}

test("all four pages load one local controller and expose the same choices", () => {
  for (const file of ["index.html", "workbench.html", "agentcore/index.html", "agentcore-member-services/index.html"]) {
    const url = new URL("../catalog/" + file, import.meta.url);
    const html = readFileSync(url, "utf8");
    const script = html.match(/<script src="([^"]*theme\.js)"/);
    assert.equal(new URL(script[1], url).href, new URL("../catalog/theme.js", import.meta.url).href);
    assert.deepEqual([...html.matchAll(/data-theme-choice="([^"]+)"/g)].map(m => m[1]), choices);
  }
});

test("system is live, explicit changes persist, unrelated events are ignored", async () => {
  const p = await page({ stored: "invalid", dark: true });
  assert.equal(p.firstPaint, "dark");
  p.expect("dark", "system");
  p.os(false);
  p.expect("light", "system");
  p.choose("light");
  p.os(true);
  p.expect("light", "light");
  p.external("dark", "unrelated");
  p.expect("light", "light");
  p.resume("dark");
  p.expect("dark", "dark");
  p.external(null, null);
  p.expect("dark", "system");
  assert.deepEqual(p.writes, ["light"]);
});

test("only valid URL choices can replace a saved choice", async () => {
  const p = await page({ stored: "dark", search: "?theme=invalid" });
  p.expect("dark", "dark");
  assert.deepEqual(p.writes, []);
  const q = await page({ stored: "light", search: "?theme=dark" });
  q.expect("dark", "dark");
  assert.deepEqual(q.writes, ["dark"]);
});

for (const blocked of ["read", "write"]) {
  test("a failed " + blocked + " keeps manual overrides in this document", async () => {
    const p = await page({ blocked });
    p.choose("dark");
    p.os(true);
    p.os(false);
    p.resume("light");
    p.expect("dark", "dark");
    p.choose("system");
    p.expect("light", "system");
    assert.deepEqual(p.writes, []);
  });
}
