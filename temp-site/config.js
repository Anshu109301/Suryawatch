// Temporary site only, in place of config.js: answers the app's server calls with its own backend, run in this browser.
window.SURYAWATCH_API = "/api";
(() => {
  const worker = new Worker("engine/engine.js");
  const waiting = {}; let n = 0, failed = "";
  const netFetch = window.fetch.bind(window);
  const bar = document.createElement("div");
  bar.id = "temp-bar"; bar.setAttribute("role", "status");
  const css = document.createElement("style");
  css.textContent = "#temp-bar{background:#fff3cd;color:#3d3000;font:14px/1.4 Inter,'Noto Sans Devanagari',sans-serif;padding:8px 16px;text-align:center}@media print{#temp-bar{display:none}}";
  document.head.append(css); document.body.prepend(bar);
  const hindi = () => { try { return localStorage.getItem("suryawatch.lang") === "hi"; } catch (_) { return false; } };
  const show = (en, hi) => { bar.textContent = hindi() ? hi : en; };
  show("Starting the test site...", "टेस्ट साइट शुरू हो रही है...");
  const alerts = document.getElementById("a-msg");          // no email from here
  if (alerts) alerts.closest("section").style.display = "none";

  worker.onmessage = ({ data: m }) => {
    if (m.type === "progress") show(`Starting the test site: ${m.mb} MB loaded. The first visit takes longer.`, `टेस्ट साइट शुरू हो रही है: ${m.mb} MB लोड हुआ। पहली बार ज़्यादा समय लगता है।`);
    if (m.type === "ready") show("Test site: what you save stays only in this browser. AI photo reading, email alerts and shared links are off.",
      "टेस्ट साइट: आपका डेटा सिर्फ़ इसी ब्राउज़र में रहता है। AI से फ़ोटो पढ़ना, ईमेल अलर्ट और शेयर लिंक बंद हैं।");
    if (m.type === "failed") stop(m.error);
    if (m.type === "answer") { const w = waiting[m.id]; delete waiting[m.id]; if (w) w(m); }
  };
  worker.onerror = (e) => stop(e.message || "the browser blocked it");
  function stop(why) {
    failed = "The test site could not start: " + why;
    show(failed, "टेस्ट साइट शुरू नहीं हो सकी: " + why);
    for (const id in waiting) { waiting[id]({ error: failed }); delete waiting[id]; }
  }
  window.fetch = (url, o = {}) => {
    if (!String(url).startsWith("/api")) return netFetch(url, o);
    if (failed) return Promise.reject(new Error(failed));
    return new Promise((ok, no) => {
      waiting[++n] = (m) => (m.error ? no(new Error(m.error)) : ok(new Response(m.res.body, { status: m.res.status, headers: m.res.headers })));
      worker.postMessage({ id: n, method: o.method || "GET", path: String(url).slice(4), body: o.body });
    });
  };
})();
