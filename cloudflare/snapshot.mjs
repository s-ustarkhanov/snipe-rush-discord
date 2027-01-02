// Запоминает уже запущенный Python: в браузере он просыпается за доли секунды, а не собирается заново.
import { readFileSync, writeFileSync } from "node:fs";
import { resolve } from "node:path";
import { pathToFileURL } from "node:url";
import { gzipSync } from "node:zlib";
const [dir, out] = process.argv.slice(2), { loadPyodide } = await import(pathToFileURL(resolve(dir, "pyodide.mjs")));
const py = await loadPyodide({ _makeSnapshot: true });
py.runPython("import base64,configparser,contextlib,datetime,hashlib,html,json,mimetypes,random,re,secrets,tempfile,traceback,urllib.error,urllib.parse,urllib.request,uuid,xml.sax.saxutils");
const snap = py.makeMemorySnapshot();
const back = await loadPyodide({ _loadSnapshot: snap }); // проверка: просыпается и считает
if (back.runPython("import json; json.dumps(6 * 7)") !== "42") throw new Error("snapshot is broken");
writeFileSync(out, gzipSync(snap, { level: 9 }));
console.log(`снимок: ${Math.round(readFileSync(out).length / 1024)} КБ`);
