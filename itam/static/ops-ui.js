// Shared dashboard helpers.
(function () {
  const root = document.documentElement;
  try {
    const t = localStorage.getItem("ops-theme");
    if (t ? t === "dark" : matchMedia("(prefers-color-scheme: dark)").matches) root.classList.add("dark");
  } catch (e) { root.classList.add("dark"); }

  window.ops = {
    toggleTheme() {
      root.classList.toggle("dark");
      try { localStorage.setItem("ops-theme", root.classList.contains("dark") ? "dark" : "light"); } catch (e) {}
      if (window.onThemeChange) window.onThemeChange();
    },
    async api(path, opts) {
      const res = await fetch(path, opts);
      if (!res.ok) {
        let msg = res.statusText;
        try { msg = (await res.json()).detail || msg; } catch (e) {}
        throw new Error(msg);
      }
      const ct = res.headers.get("content-type") || "";
      return ct.includes("json") ? res.json() : res.text();
    },
    esc(v) {
      return String(v ?? "").replace(/[&<>"']/g, (c) => ({ "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c]));
    },
    pill(v) { const s = ops.esc(v || "-"); return `<span class="pill ${s.toLowerCase().replace(/\s+/g, "-")}">${s}</span>`; },
    fmtDate(v) { return v ? `<span style="white-space:nowrap">${ops.esc(String(v).slice(0, 10))}</span>` : "-"; },
    toast(msg) {
      let t = document.querySelector(".toast");
      if (!t) { t = document.createElement("div"); t.className = "toast"; document.body.appendChild(t); }
      t.textContent = msg; t.classList.add("show"); setTimeout(() => t.classList.remove("show"), 2200);
    },
    table(el, cols, rows, empty = "No data") {
      if (!rows.length) { el.innerHTML = `<div class="empty">${empty}</div>`; return; }
      el.innerHTML = `<table><thead><tr>${cols.map((c) => `<th>${c.label}</th>`).join("")}</tr></thead><tbody>${rows
        .map((r) => `<tr>${cols.map((c) => `<td>${c.render ? c.render(r) : ops.esc(r[c.key])}</td>`).join("")}</tr>`)
        .join("")}</tbody></table>`;
    },
    chartColors() {
      const cs = getComputedStyle(root);
      return { fg: cs.getPropertyValue("--muted").trim(), grid: cs.getPropertyValue("--border").trim(), accent: cs.getPropertyValue("--accent").trim() };
    },
  };
})();
