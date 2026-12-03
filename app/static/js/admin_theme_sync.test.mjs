// Unit tests for admin_theme_sync.js: the pure helpers only. Run: node --test <this file>.
import { createRequire } from "node:module";
import { test } from "node:test";
import assert from "node:assert/strict";

const require = createRequire(import.meta.url);
const { adminChoiceFromApp, adminChoiceFromJson } = require("./admin_theme_sync.js");

test("the app value maps to the admin choice; anything but light and dark is auto", () => {
  assert.equal(adminChoiceFromApp("light"), "light");
  assert.equal(adminChoiceFromApp("dark"), "dark");
  assert.equal(adminChoiceFromApp(null), "auto");
  assert.equal(adminChoiceFromApp("auto"), "auto");
  assert.equal(adminChoiceFromApp("blue"), "auto");
});

test("Unfold's JSON value maps to a choice; unreadable text is auto", () => {
  assert.equal(adminChoiceFromJson('"dark"'), "dark");
  assert.equal(adminChoiceFromJson('"light"'), "light");
  assert.equal(adminChoiceFromJson('"auto"'), "auto");
  assert.equal(adminChoiceFromJson("dark"), "auto");
  assert.equal(adminChoiceFromJson(null), "auto");
});
