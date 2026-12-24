(function () {
  var toggle = document.querySelector(".nav-toggle");
  var nav = document.querySelector("#site-nav");
  if (toggle && nav) {
    toggle.addEventListener("click", function () {
      var open = toggle.getAttribute("aria-expanded") === "true";
      toggle.setAttribute("aria-expanded", String(!open));
      nav.classList.toggle("is-open", !open);
    });
  }

  /* Listing request email obfuscation */
  var links = document.querySelectorAll("a.js-listing-email[data-user][data-domain]");
  if (links.length) {
    var subject = "Get listed: [business name]";
    var body = [
      "Business name:",
      "Phone:",
      "Website:",
      "Cities served:",
      "Appliances repaired:",
      "Independently owned (yes/no):",
      "",
      "Anything else we should verify:",
      ""
    ].join("\n");
    var href =
      "mailto:" +
      links[0].getAttribute("data-user") +
      "@" +
      links[0].getAttribute("data-domain") +
      "?subject=" +
      encodeURIComponent(subject) +
      "&body=" +
      encodeURIComponent(body);
    links.forEach(function (a) {
      var addr = a.getAttribute("data-user") + "@" + a.getAttribute("data-domain");
      a.setAttribute("href", href);
      if (!a.classList.contains("btn")) {
        a.textContent = addr;
      }
    });
  }

  /* Copy snippet buttons (/for-shops/) */
  document.querySelectorAll("[data-copy-target]").forEach(function (btn) {
    btn.addEventListener("click", function () {
      var el = document.getElementById(btn.getAttribute("data-copy-target"));
      if (!el) return;
      var text = el.textContent || el.value || "";
      function done() {
        var original = btn.getAttribute("data-label") || "Copy HTML";
        btn.textContent = "Copied";
        setTimeout(function () { btn.textContent = original; }, 1600);
      }
      if (navigator.clipboard && navigator.clipboard.writeText) {
        navigator.clipboard.writeText(text).then(done).catch(function () {});
      }
    });
  });

  /* Respect prefers-reduced-motion on ambient hero video */
  var reducedMotion = window.matchMedia && window.matchMedia("(prefers-reduced-motion: reduce)").matches;
  if (reducedMotion) {
    document.querySelectorAll("video[data-ambient]").forEach(function (v) {
      v.pause();
      v.removeAttribute("autoplay");
    });
  }

  /* Homepage Quick Directory Finder */
  var finder = document.querySelector("[data-quick-finder]");
  if (finder) {
    var areaSel = finder.querySelector("[data-qf-area]");
    var appSel = finder.querySelector("[data-qf-app]");
    finder.addEventListener("submit", function (ev) {
      ev.preventDefault();
      var area = areaSel ? areaSel.value : "phoenix";
      var app = appSel ? appSel.value : "";
      var base = finder.getAttribute("data-base") || "";
      var target = "";
      if (area.indexOf("/") !== -1) {
        /* Specific subcity selected, e.g. phoenix/mesa */
        target = "/" + area + "/";
      } else if (app) {
        target = "/" + area + "/" + app + "/";
      } else {
        target = "/" + area + "/";
      }
      window.location.href = base + target;
    });
  }

  /* Directory shop filter & sort toolbar */
  document.querySelectorAll("[data-shop-toolbar]").forEach(function (toolbar) {
    var gridId = toolbar.getAttribute("data-shop-toolbar");
    var grid = document.getElementById(gridId);
    if (!grid) return;
    var cards = Array.prototype.slice.call(grid.querySelectorAll(".listing-card"));
    if (!cards.length) return;
    cards.forEach(function (c, idx) { c.setAttribute("data-orig-idx", String(idx)); });

    var searchInput = toolbar.querySelector("[data-sf-search]");
    var sortSel = toolbar.querySelector("[data-sf-sort]");
    var chips = Array.prototype.slice.call(toolbar.querySelectorAll("[data-sf-chip]"));
    var countEl = toolbar.querySelector("[data-sf-count]");
    var emptyEl = document.getElementById(gridId + "-empty");
    var activeChip = "all";

    function apply() {
      var q = (searchInput ? searchInput.value : "").trim().toLowerCase();
      var visible = 0;

      cards.forEach(function (card) {
        var hay = (
          (card.getAttribute("data-search") || "") + " " + card.textContent
        ).toLowerCase();
        var matchSearch = !q || hay.indexOf(q) !== -1;
        var matchChip = true;
        if (activeChip === "owner") {
          var fl = card.getAttribute("data-flags") || "";
          matchChip = fl.indexOf("owner-operated") !== -1 || fl.indexOf("family-owned") !== -1 || fl.indexOf("veteran-owned") !== -1;
        } else if (activeChip === "fee") {
          matchChip = card.getAttribute("data-has-fee") === "1";
        } else if (activeChip === "license") {
          matchChip = card.getAttribute("data-has-license") === "1";
        }
        var show = matchSearch && matchChip;
        card.hidden = !show;
        if (show) visible++;
      });

      var sortBy = sortSel ? sortSel.value : "default";
      var sorted = cards.slice().sort(function (a, b) {
        if (sortBy === "az") {
          return (a.getAttribute("data-name") || "").localeCompare(b.getAttribute("data-name") || "");
        }
        if (sortBy === "apps") {
          return Number(b.getAttribute("data-apps-count") || 0) - Number(a.getAttribute("data-apps-count") || 0);
        }
        return Number(a.getAttribute("data-orig-idx") || 0) - Number(b.getAttribute("data-orig-idx") || 0);
      });
      sorted.forEach(function (c) { grid.appendChild(c); });

      if (countEl) {
        countEl.textContent = "Showing " + visible + " of " + cards.length + " shops";
      }
      if (emptyEl) {
        emptyEl.hidden = visible > 0;
      }
    }

    if (searchInput) searchInput.addEventListener("input", apply);
    if (sortSel) sortSel.addEventListener("change", apply);
    chips.forEach(function (btn) {
      btn.addEventListener("click", function () {
        activeChip = btn.getAttribute("data-sf-chip") || "all";
        chips.forEach(function (b) {
          var on = b === btn;
          b.classList.toggle("is-active", on);
          b.setAttribute("aria-pressed", String(on));
        });
        apply();
      });
    });
  });
})();
