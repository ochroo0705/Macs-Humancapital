// One theme choice for the app and the Django admin (step 7g, finding 8).
// The app keeps its choice in localStorage "theme": "light" or "dark"; nothing saved means auto. django-unfold keeps its
// own in the Alpine persist key "adminTheme" (set with .as(), so no _x_ prefix) as a JSON string ("auto", "light" or "dark"). This script, loaded in the
// admin <head> before Alpine starts (it is deferred), copies the app's choice into Unfold's key, and copies Unfold's
// switch back to "theme". Every storage call is wrapped: a blocked storage must not break the page.
// The pure helpers are exported under Node (admin_theme_sync.test.mjs).
(function () {
  "use strict";

  var APP_KEY = "theme";
  var ADMIN_KEY = "adminTheme";

  // The app's stored value as an admin choice: only "light" and "dark" count, anything else is auto.
  function adminChoiceFromApp(stored) {
    return stored === "light" || stored === "dark" ? stored : "auto";
  }

  // The value Unfold stores (JSON text) as an admin choice; unreadable text is auto.
  function adminChoiceFromJson(text) {
    try {
      var v = JSON.parse(text);
      return v === "light" || v === "dark" ? v : "auto";
    } catch (e) {
      return "auto";
    }
  }

  var api = { adminChoiceFromApp: adminChoiceFromApp, adminChoiceFromJson: adminChoiceFromJson };
  if (typeof module !== "undefined" && module.exports) {
    module.exports = api;
    return;
  }

  var store;
  try {
    store = window.localStorage;
    // Start the admin from the app's choice.
    var want = adminChoiceFromApp(store.getItem(APP_KEY));
    if (adminChoiceFromJson(store.getItem(ADMIN_KEY)) !== want || store.getItem(ADMIN_KEY) === null) {
      store.setItem(ADMIN_KEY, JSON.stringify(want));
    }
  } catch (e) {
    return;
  }

  // Unfold's switch writes its key through setItem: pass the change on to the app's key.
  var original = Storage.prototype.setItem;
  Storage.prototype.setItem = function (key, value) {
    original.apply(this, arguments);
    if (this === store && key === ADMIN_KEY) {
      try {
        var choice = adminChoiceFromJson(value);
        if (choice === "auto") store.removeItem(APP_KEY);
        else original.call(store, APP_KEY, choice);
      } catch (e) {
        // Storage blocked: the choice lasts until the page changes.
      }
    }
  };
})();
