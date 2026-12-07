import assert from "node:assert/strict";
import test from "node:test";

import {
  mountMunicipalitySearch,
  normalizeSearchText,
  searchMunicipalities,
} from "../web/ui.js";

const municipalities = [
  { code: "001001", name: "Agliè", region_name: "Piemonte" },
  { code: "001002", name: "Airasca", region_name: "Piemonte" },
  { code: "016001", name: "Bergamo", region_name: "Lombardia" },
];

test("municipality search ignores accents and ranks name prefixes first", () => {
  assert.equal(normalizeSearchText("  Agliè "), "aglie");
  assert.deepEqual(searchMunicipalities(municipalities, "AGLIE"), [municipalities[0]]);
  assert.deepEqual(searchMunicipalities(municipalities, "001"), [
    municipalities[0],
    municipalities[1],
  ]);
});

test("municipality search limits results and requires at least two characters", () => {
  assert.deepEqual(searchMunicipalities(municipalities, "A"), []);
  assert.deepEqual(searchMunicipalities(municipalities, "a", 1), []);
  assert.throws(() => searchMunicipalities(municipalities, "ag", 0), RangeError);
});

test("accessible search results select a municipality and Escape clears the list", () => {
  const originalDocument = globalThis.document;
  class Element {
    children = [];
    listeners = new Map();
    value = "";
    hidden = false;
    textContent = "";

    addEventListener(name, callback) {
      this.listeners.set(name, callback);
    }

    append(...children) {
      this.children.push(...children);
    }

    replaceChildren(...children) {
      this.children = children;
    }

    dispatch(name, event = {}) {
      this.listeners.get(name)?.(event);
    }
  }
  globalThis.document = { createElement: () => new Element() };
  try {
    const input = new Element();
    const results = new Element();
    const status = new Element();
    let selected = null;
    mountMunicipalitySearch({
      input,
      results,
      status,
      municipalities,
      onSelect: (municipality) => { selected = municipality; },
    });
    input.value = "aglie";
    input.dispatch("input");
    assert.equal(results.hidden, false);
    assert.equal(results.children.length, 1);
    results.children[0].children[0].dispatch("click");
    assert.equal(selected, municipalities[0]);
    assert.match(status.textContent, /punto comunale localizzato/);

    input.value = "be";
    input.dispatch("input");
    input.dispatch("keydown", { key: "Escape" });
    assert.equal(results.hidden, true);
    assert.equal(results.children.length, 0);
  } finally {
    if (originalDocument === undefined) delete globalThis.document;
    else globalThis.document = originalDocument;
  }
});
