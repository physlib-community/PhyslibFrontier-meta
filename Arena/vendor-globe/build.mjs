import { spawnSync } from "node:child_process";
import { writeFile } from "node:fs/promises";
import { dirname, resolve } from "node:path";
import { fileURLToPath } from "node:url";

const directory = dirname(fileURLToPath(import.meta.url));
const dependencies = process.argv[2];
if (!dependencies) throw new Error("Pass the official Physlib website's web2/node_modules directory.");

const response = await fetch("https://physlib.io/globe", { signal: AbortSignal.timeout(10000) });
if (!response.ok) throw new Error(`Physlib Globe returned ${response.status}`);
const frames = [...(await response.text()).matchAll(/<script>self\.__next_f\.push\((.*?)\)<\/script>/gs)];
const stream = frames.map(match => JSON.parse(match[1])).filter(frame => frame[0] === 1)
  .map(frame => frame[1]).join("");

function officialPaths(key) {
  const prefix = `"${key}":`;
  const offset = stream.indexOf(`${prefix}{`);
  const content = offset >= 0 && stream.slice(offset + prefix.length).match(/^\{[^{}]*\}/)?.[0];
  if (!content) throw new Error(`Published Physlib Globe no longer exposes ${key}`);
  return JSON.parse(content);
}

const references = officialPaths("referencePaths");
const folders = officialPaths("folderPaths");
const docModules = [], renamed = {};
for (const [path, destination] of Object.entries(references)) {
  if (destination === `/docs/${path}.html`) docModules.push(path);
  else renamed[path] = destination;
}
await writeFile(resolve(directory, "source/official-paths.json"), JSON.stringify({ docModules, renamed, folders }) + "\n");

const globeNotice = '/* Includes Physlib Globe code adapted for Arena from Kernel-Science/physlib-website (Apache-2.0). See vendor-globe/UPSTREAM.md and LICENSE.physlib-website in the Arena source. */';
const build = spawnSync("npm", ["exec", "--yes", "--package", "esbuild@0.28.2", "--", "esbuild",
  "source/entry.tsx", "--bundle", "--format=esm", "--platform=browser", "--target=es2022", "--minify",
  "--define:process.env.NODE_ENV=\"production\"", "--alias:next/link=./source/next-runtime.tsx",
  `--banner:js=${globeNotice}`, `--banner:css=${globeNotice}`,
  "--legal-comments=eof", "--outfile=../public/vendor-globe/physlib-globe.js"], {
  cwd: directory,
  env: { ...process.env, NODE_PATH: resolve(dependencies) },
  stdio: "inherit",
});
if (build.error) throw build.error;
process.exitCode = build.status ?? 1;
