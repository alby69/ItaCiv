import assert from "node:assert/strict";
import test from "node:test";

import {
  parseMapUrlState,
  writeMapUrlState,
} from "../web/map-url-state.js";

test("URL state restores view, lens, selection, layer toggles, and camera", () => {
  const state = parseMapUrlState(
    "?view=regions&lens=popolazione&region=09&cell=27&cx=0.52&cy=0.39&z=2.5&hydro=0&transport=1",
  );
  assert.deepEqual(state, {
    view: "regions",
    lens: "popolazione",
    cell: 27,
    region: "09",
    camera: { centerX: 0.52, centerY: 0.39, zoom: 2.5 },
    hydroVisible: false,
    transportVisible: true,
  });
});

test("invalid URL state fields fall back without accepting malformed camera values", () => {
  const state = parseMapUrlState(
    "?view=unknown&lens=missing&cell=-1&cx=nope&cy=0.5&z=0&hydro=maybe",
  );
  assert.deepEqual(state, {
    view: "hex",
    lens: "missing",
    cell: null,
    region: null,
    camera: null,
    hydroVisible: null,
    transportVisible: null,
  });
});

test("URL writer preserves unrelated query parameters and the page fragment", () => {
  const browser = {
    location: { href: "https://example.test/map?campaign=spring&lens=old#about" },
    history: {
      state: { source: "test" },
      replaceState(state, _title, url) {
        this.state = state;
        browser.location.href = url.href;
      },
    },
  };
  writeMapUrlState({
    view: "hex",
    lens: "cover",
    cell: 81,
    region: null,
    camera: { centerX: 0.123456789, centerY: 0.987654321, zoom: 1.23456 },
    hydroVisible: true,
    transportVisible: false,
  }, browser);

  const url = new URL(browser.location.href);
  assert.equal(url.searchParams.get("campaign"), "spring");
  assert.equal(url.searchParams.get("view"), "hex");
  assert.equal(url.searchParams.get("lens"), "cover");
  assert.equal(url.searchParams.get("cell"), "81");
  assert.equal(url.searchParams.get("cx"), "0.1234568");
  assert.equal(url.searchParams.get("cy"), "0.9876543");
  assert.equal(url.searchParams.get("z"), "1.235");
  assert.equal(url.searchParams.get("hydro"), "1");
  assert.equal(url.searchParams.get("transport"), "0");
  assert.equal(url.hash, "#about");
});
