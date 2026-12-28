// Runs the SuryaWatch backend (backend.json) in Python inside the browser. Saved data lives in this browser's IndexedDB.
const store = (mode, act) => new Promise((ok, no) => {
  const r = indexedDB.open("suryawatch-temp", 1);
  r.onupgradeneeded = () => r.result.createObjectStore("kv");
  r.onerror = () => no(r.error);
  r.onsuccess = () => { const t = r.result.transaction("kv", mode), q = act(t.objectStore("kv")); t.oncomplete = () => { ok(q.result); r.result.close(); }; t.onerror = () => no(t.error); };
});
const DB = "/data/local_db.json";
const load = () => store("readonly", (s) => s.get("db")).catch(() => null);
const save = (text) => store("readwrite", (s) => s.put(text, "db")).catch(() => null);

let got = 0; const netFetch = self.fetch.bind(self);
self.fetch = async (u, o) => {                              // count what is downloaded, so a slow start shows progress
  const res = await netFetch(u, o); if (!res.ok || !res.body) return res;
  const count = new TransformStream({ transform(c, t) { got += c.length; postMessage({ type: "progress", mb: (got / 1e6).toFixed(1) }); t.enqueue(c); } });
  return new Response(res.body.pipeThrough(count), { status: res.status, headers: res.headers });
};

const started = (async () => {
  importScripts("pyodide.js");
  const base = self.location.href.replace(/[^/]*$/, "");
  const [py, files] = await Promise.all([loadPyodide({ indexURL: base }), fetch("backend.json").then((r) => r.json())]);
  py.FS.mkdir("/backend"); py.FS.mkdir("/data");
  for (const f of files) py.FS.writeFile("/backend/" + f.file, f.code);
  py.runPython(await (await fetch("boot.py")).text());
  postMessage({ type: "ready" });
  return { py, call: py.globals.get("call") };
})();
started.catch((e) => postMessage({ type: "failed", error: String(e.message || e) }));

let turn = Promise.resolve();
self.onmessage = ({ data: m }) => {                         // one at a time, on the newest saved data (another tab may have changed it)
  turn = turn.then(async () => {
    try {
      const { py, call } = await started, kept = await load();
      if (kept) py.FS.writeFile(DB, kept);
      const res = JSON.parse(call(m.method, m.path, m.body ?? null));
      const now = py.FS.analyzePath(DB).exists ? py.FS.readFile(DB, { encoding: "utf8" }) : null;
      if (now && now !== kept) await save(now);
      postMessage({ type: "answer", id: m.id, res });
    } catch (e) { postMessage({ type: "answer", id: m.id, error: String(e.message || e) }); }
  });
};
