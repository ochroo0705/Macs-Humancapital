// The assistant workspace chat dock (#ws-chat-pane) can be dragged by its top grip and resized from its top, left and
// right edges and its top corners, with a short settle motion on release (docs/UI_RULES.md §4d «Chat dock»).
//
// The dock starts where the CSS puts it (fixed, bottom centre). The first drag or resize turns that place into explicit
// left, top, width and height (inline style); a double click or Home on the grip puts it back with a motion. The place
// is kept in localStorage per browser. Below 640 px the dock keeps its CSS place: it is a full-width bar there.
// The chat pane's content is swapped by htmx (innerHTML), so the grip and handles are put back after every swap.
// The pure helpers are exported under Node (dock.test.mjs); in the browser only the DOM wiring runs.
(function () {
  "use strict";

  var MARGIN = 8; // the dock never touches the screen edge closer than this
  var SNAP_MARGIN = 16; // the gap it sits at when it snaps to an edge
  var SNAP_DISTANCE = 24; // a release this close to an edge (or the centre line) snaps to it
  var MIN_WIDTH = 320;
  var MIN_HEIGHT = 140;
  var KEY_STEP = 16;
  var KEY_STEP_BIG = 64;
  var RESIZE_STEP = 32;
  var SETTLE_MS = 260; // longer than the CSS settle transition (240 ms in input.css), so it never cuts it short
  var MIN_VIEWPORT = 640; // below this width the dock is not movable
  var STORE_KEY = "hr.wsDock.v1";

  // The dock never goes higher than this: the bottom of the sticky top bar plus MARGIN, so it cannot be dragged under the
  // bar and lost. The page sets it from the bar (setTopInset); without a bar it is just MARGIN.
  var topMin = MARGIN;
  function setTopInset(px) {
    topMin = MARGIN + Math.max(0, px || 0);
  }

  // ---- Pure helpers (no DOM) ----

  function limit(value, low, high) {
    return Math.max(low, Math.min(high, value));
  }

  // A rect {left, top, width, height} kept inside the viewport: not smaller than the minimum, not bigger than the screen
  // less the margin, and fully visible.
  function clampRect(rect, vw, vh) {
    var width = limit(rect.width, Math.min(MIN_WIDTH, vw - 2 * MARGIN), vw - 2 * MARGIN);
    var height = limit(rect.height, Math.min(MIN_HEIGHT, vh - topMin - MARGIN), vh - topMin - MARGIN);
    return {
      left: limit(rect.left, MARGIN, Math.max(MARGIN, vw - width - MARGIN)),
      top: limit(rect.top, topMin, Math.max(topMin, vh - height - MARGIN)),
      width: width,
      height: height,
    };
  }

  // On release the dock snaps to the left, right, top or bottom gap, and to the horizontal centre, when it is within
  // SNAP_DISTANCE of it. The size is not changed.
  function snapRect(rect, vw, vh) {
    var left = rect.left;
    var top = rect.top;
    var right = vw - rect.left - rect.width;
    var bottom = vh - rect.top - rect.height;
    if (Math.abs(left - SNAP_MARGIN) <= SNAP_DISTANCE) left = SNAP_MARGIN;
    else if (Math.abs(right - SNAP_MARGIN) <= SNAP_DISTANCE) left = vw - rect.width - SNAP_MARGIN;
    else if (Math.abs(rect.left + rect.width / 2 - vw / 2) <= SNAP_DISTANCE) left = (vw - rect.width) / 2;
    if (Math.abs(top - topMin) <= SNAP_DISTANCE) top = topMin;
    else if (Math.abs(bottom - SNAP_MARGIN) <= SNAP_DISTANCE) top = vh - rect.height - SNAP_MARGIN;
    return { left: left, top: top, width: rect.width, height: rect.height };
  }

  // The rect after dragging a handle by (dx, dy) from the start rect. The handle names the edges it holds: n, w, e, nw,
  // ne. The opposite edges stay where they are; the result is clamped to the minimum and to the screen.
  function resizeRect(start, handle, dx, dy, vw, vh) {
    var left = start.left;
    var top = start.top;
    var right = start.left + start.width;
    var bottom = start.top + start.height;
    if (handle.indexOf("w") >= 0) left = limit(start.left + dx, MARGIN, right - Math.min(MIN_WIDTH, right - MARGIN));
    if (handle.indexOf("e") >= 0) right = limit(right + dx, left + Math.min(MIN_WIDTH, vw - MARGIN - left), vw - MARGIN);
    if (handle.indexOf("n") >= 0) top = limit(start.top + dy, topMin, bottom - Math.min(MIN_HEIGHT, bottom - topMin));
    return { left: left, top: top, width: right - left, height: bottom - top };
  }

  // Arrow keys on the grip: the rect moved by a step (plain) or resized by a step (Shift), then clamped.
  function keyRect(rect, key, resize, big, vw, vh) {
    var step = resize ? RESIZE_STEP : big ? KEY_STEP_BIG : KEY_STEP;
    var next = { left: rect.left, top: rect.top, width: rect.width, height: rect.height };
    if (resize) {
      if (key === "ArrowLeft") next.width -= step;
      else if (key === "ArrowRight") next.width += step;
      else if (key === "ArrowUp") {
        next.top -= step;
        next.height += step;
      } else if (key === "ArrowDown") {
        next.top += step;
        next.height -= step;
      } else return null;
    } else if (key === "ArrowLeft") next.left -= step;
    else if (key === "ArrowRight") next.left += step;
    else if (key === "ArrowUp") next.top -= step;
    else if (key === "ArrowDown") next.top += step;
    else return null;
    return clampRect(next, vw, vh);
  }

  var helpers = { clampRect: clampRect, snapRect: snapRect, resizeRect: resizeRect, keyRect: keyRect, setTopInset: setTopInset };
  if (typeof module !== "undefined" && module.exports) module.exports = helpers;
  if (typeof document === "undefined") return;

  // ---- Page wiring ----

  var HANDLES = ["n", "w", "e", "nw", "ne"];
  var GRIP_LABEL = "Чатыг зөөх. Сумаар шилжүүлнэ, Shift ба сумаар хэмжээг өөрчилнө, Home дарвал анхны байрлал руу буцна.";
  var settleTimer = 0;
  var lastRect = null; // the place last written, which the dock is on its way to while it settles
  var sized = false; // the viewer has resized the dock: its height is fixed too; a dock that was only moved keeps its own height

  function pane() {
    return document.getElementById("ws-chat-pane");
  }

  function movable() {
    return window.innerWidth >= MIN_VIEWPORT;
  }

  function reduced() {
    return !!(window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches);
  }

  function currentRect(el) {
    var r = el.getBoundingClientRect();
    return { left: r.left, top: r.top, width: r.width, height: r.height };
  }

  // Writes the rect as the dock's own place: top-left anchored, no centring transform, a fixed width, and a fixed height
  // only once the viewer has resized it.
  function apply(el, rect) {
    lastRect = rect;
    el.style.translate = "none";
    el.style.transform = "none";
    el.style.bottom = "auto";
    el.style.left = rect.left + "px";
    el.style.top = rect.top + "px";
    el.style.width = rect.width + "px";
    if (sized) {
      el.style.height = rect.height + "px";
      el.setAttribute("data-sized", "");
    } else {
      el.style.height = "";
      el.removeAttribute("data-sized");
    }
    el.setAttribute("data-moved", "");
  }

  function clear(el) {
    ["translate", "transform", "bottom", "left", "top", "width", "height"].forEach(function (name) {
      el.style[name] = "";
    });
    el.removeAttribute("data-sized");
    el.removeAttribute("data-moved");
    sized = false;
  }

  function tellLayout() {
    window.dispatchEvent(new Event("resize")); // workspace.js re-fits the space under the table
  }

  // While the dock eases to its place, the scroll rails inside it are repainted every frame so they stay on it.
  function followRails(el) {
    if (!window.hrScrollbars) return;
    var until = Date.now() + SETTLE_MS + 40;
    (function tick() {
      window.hrScrollbars.repaintWithin(el);
      if (Date.now() < until) requestAnimationFrame(tick);
    })();
  }

  // Runs change() with the settle transition on, then takes it off again. Without motion it just runs change().
  function settle(el, change) {
    if (reduced()) {
      change();
      tellLayout();
      return;
    }
    el.setAttribute("data-settling", "");
    change();
    followRails(el);
    clearTimeout(settleTimer);
    settleTimer = setTimeout(function () {
      el.removeAttribute("data-settling");
      tellLayout();
    }, SETTLE_MS);
  }

  function save(rect) {
    try {
      window.localStorage.setItem(
        STORE_KEY,
        JSON.stringify({ left: rect.left, top: rect.top, width: rect.width, height: rect.height, sized: sized }),
      );
    } catch (err) {
      /* no storage (private window, blocked): the place is just not remembered */
    }
  }

  function forget() {
    try {
      window.localStorage.removeItem(STORE_KEY);
    } catch (err) {
      /* nothing to forget */
    }
  }

  function saved() {
    try {
      var data = JSON.parse(window.localStorage.getItem(STORE_KEY) || "null");
      if (data && ["left", "top", "width", "height"].every(function (k) { return typeof data[k] === "number" && isFinite(data[k]); })) {
        return data;
      }
    } catch (err) {
      /* a broken value is the same as none */
    }
    return null;
  }

  // Grip and handles are children of the pane, and htmx replaces the pane's children on every chat swap.
  function ensureHandles() {
    var el = pane();
    if (!el || el.querySelector("[data-ws-dock-grip]")) return;
    var grip = document.createElement("button");
    grip.type = "button";
    grip.setAttribute("data-ws-dock-grip", "");
    grip.setAttribute("aria-label", GRIP_LABEL);
    grip.title = "Чатыг зөөх (давхар товшвол анхны байрлал)";
    grip.className = "ws-dock-grip";
    var pill = document.createElement("span");
    pill.setAttribute("aria-hidden", "true");
    grip.appendChild(pill);
    el.prepend(grip);
    HANDLES.forEach(function (name) {
      var handle = document.createElement("span");
      handle.setAttribute("data-ws-dock-resize", name);
      handle.setAttribute("aria-hidden", "true");
      handle.className = "ws-dock-handle ws-dock-handle-" + name;
      el.appendChild(handle);
    });
  }

  // The sticky top bar covers the top of the screen; the dock keeps below it (measured each time: the bar can wrap).
  function viewport() {
    var bar = document.querySelector("body > header");
    setTopInset(bar ? Math.max(0, bar.getBoundingClientRect().bottom) : 0);
    return { vw: window.innerWidth, vh: window.innerHeight };
  }

  // One pointer gesture on the grip (move) or a handle (resize). `compute(dx, dy)` gives the rect for the pointer offset.
  function startGesture(event, el, compute, resizing) {
    if (event.button !== 0 || !movable()) return;
    event.preventDefault();
    if (resizing) sized = true;
    var start = currentRect(el);
    var originX = event.clientX;
    var originY = event.clientY;
    var target = event.currentTarget;
    apply(el, start); // from the CSS place to the same place, written out: no jump
    el.removeAttribute("data-settling");
    el.setAttribute("data-dragging", "");
    if (target.setPointerCapture) target.setPointerCapture(event.pointerId);
    var latest = start;
    var layoutFrame = 0;

    function move(e) {
      var v = viewport();
      latest = compute(start, e.clientX - originX, e.clientY - originY, v.vw, v.vh);
      if (resizing) apply(el, latest);
      else {
        // A plain move is only a translate (compositor, no layout per pointer move), so the log's scrollbar moves
        // with the dock instead of trailing it; left and top are written once on release.
        lastRect = latest;
        el.style.translate = latest.left - start.left + "px " + (latest.top - start.top) + "px";
      }
      if (window.hrScrollbars) window.hrScrollbars.repaintWithin(el); // the log's rail moves with the dock, same frame
      // The space under the table (and so its scrollbar) follows the dock while it moves, one refit per frame.
      if (!layoutFrame) {
        layoutFrame = requestAnimationFrame(function () {
          layoutFrame = 0;
          tellLayout();
        });
      }
    }
    function finish() {
      target.removeEventListener("pointermove", move);
      target.removeEventListener("pointerup", finish);
      target.removeEventListener("pointercancel", finish);
      el.removeAttribute("data-dragging");
      var v = viewport();
      if (!resizing) {
        apply(el, latest); // translate off, left and top on, in one step: no visible jump
        void el.offsetWidth; // drawn once as it is, so the settle transition below starts here and not at the old left/top
      }
      var rest = clampRect(snapRect(latest, v.vw, v.vh), v.vw, v.vh);
      settle(el, function () {
        apply(el, rest);
      });
      save(rest);
    }
    target.addEventListener("pointermove", move);
    target.addEventListener("pointerup", finish);
    target.addEventListener("pointercancel", finish);
  }

  function moveGesture(start, dx, dy, vw, vh) {
    return clampRect({ left: start.left + dx, top: start.top + dy, width: start.width, height: start.height }, vw, vh);
  }

  document.addEventListener("pointerdown", function (e) {
    var el = pane();
    var source = e.target instanceof Element ? e.target : null;
    if (!el || !source || !el.contains(source)) return;
    var handle = source.closest("[data-ws-dock-resize]");
    if (handle) {
      var name = handle.getAttribute("data-ws-dock-resize");
      startGesture(e, el, function (start, dx, dy, vw, vh) {
        return resizeRect(start, name, dx, dy, vw, vh);
      }, true);
    } else if (source.closest("[data-ws-dock-grip]")) {
      startGesture(e, el, moveGesture, false);
    }
  });

  // Back to the CSS place: the dock slides there, then the inline place is dropped.
  function reset() {
    var el = pane();
    if (!el || !el.hasAttribute("data-moved")) return;
    forget();
    if (reduced()) {
      clear(el);
      tellLayout();
      return;
    }
    var from = currentRect(el);
    clear(el);
    var home = currentRect(el); // where the CSS puts it
    apply(el, from);
    void el.offsetWidth; // the written place must be drawn once, so the transition has a start
    settle(el, function () {
      apply(el, home);
    });
    clearTimeout(settleTimer);
    settleTimer = setTimeout(function () {
      el.removeAttribute("data-settling");
      clear(el);
      tellLayout();
    }, SETTLE_MS);
  }

  document.addEventListener("dblclick", function (e) {
    if (e.target instanceof Element && e.target.closest("[data-ws-dock-grip]")) reset();
  });

  document.addEventListener("keydown", function (e) {
    var el = pane();
    var grip = e.target instanceof Element ? e.target.closest("[data-ws-dock-grip]") : null;
    if (!el || !grip || !movable()) return;
    if (e.key === "Home") {
      e.preventDefault();
      reset();
      return;
    }
    var v = viewport();
    // While a step is still settling the dock is part way there: the next step starts from where it is going, and the
    // first step turns the CSS place into a written one at once (no slide from the centring transform).
    var from = el.hasAttribute("data-settling") && lastRect ? lastRect : currentRect(el);
    var next = keyRect(from, e.key, e.shiftKey, e.altKey, v.vw, v.vh);
    if (!next) return;
    e.preventDefault();
    if (!el.hasAttribute("data-moved")) {
      apply(el, from);
      void el.offsetWidth;
    }
    if (e.shiftKey) sized = true;
    settle(el, function () {
      apply(el, next);
    });
    save(next);
  });

  // A swap of the chat pane replaces its children: the grip and handles come back.
  document.addEventListener("htmx:afterSettle", function (e) {
    if (e.target instanceof Element && e.target.id === "ws-chat-pane") ensureHandles();
  });

  // A smaller window pulls the dock back inside it; below the movable width the CSS place is used again.
  window.addEventListener("resize", function () {
    var el = pane();
    if (!el || !el.hasAttribute("data-moved") || el.hasAttribute("data-dragging")) return;
    if (!movable()) {
      clear(el);
      return;
    }
    var v = viewport();
    var rect = clampRect(currentRect(el), v.vw, v.vh);
    apply(el, rect);
  });

  function restore() {
    var el = pane();
    if (!el) return;
    ensureHandles();
    var rect = saved();
    if (!rect || !movable()) return;
    sized = rect.sized === true;
    var v = viewport();
    apply(el, clampRect(rect, v.vw, v.vh));
    tellLayout();
  }

  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", restore);
  else restore();
})();
