// Мотор пульта: код бота на Python работает здесь, в отдельном потоке браузера, и не мешает окну.
import { loadPyodide } from "./py/pyodide.mjs";

self.syncHttp = (method, url, headers, body) => {
  const x = new XMLHttpRequest();
  try {
    x.open(method, url, false);
    x.responseType = "arraybuffer";
    const outside = url.startsWith("https://");
    if (!outside) x.setRequestHeader("X-Panel", "1");
    for (const [k, v] of Object.entries(JSON.parse(headers))) x.setRequestHeader(k, v);
    x.send(body ?? null);
    return { status: x.status, body: new Uint8Array(x.response), retry: Number(outside ? 0 : x.getResponseHeader("Retry-After")) || 1 };
  } catch {
    return { status: 0, body: null, retry: 1 };
  }
};

const ready = (async () => {
  const py = await loadPyodide({ indexURL: new URL("./py/", import.meta.url).href });
  const zip = await (await fetch("./bot.zip")).arrayBuffer();
  py.unpackArchive(zip, "zip", { extractDir: "/bot" });
  py.runPython("import sys; sys.path.insert(0, '/bot/app'); import web");
  return py.globals.get("web").call;
})();

ready.then(() => postMessage({ ready: true }), e => postMessage({ broken: String(e).slice(-600) }));
onmessage = async ({ data: { id, name, args } }) => {
  try {
    const call = await ready;
    postMessage({ id, answer: JSON.parse(call(name, JSON.stringify(args))) });
  } catch (e) {
    postMessage({ id, answer: { ok: false, error: "Пульт не загрузился. Обнови страницу. " + String(e).slice(-300) } });
  }
};
