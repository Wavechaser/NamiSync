// Native ESM graphs keep production import declarations intact. The Python
// probe runner owns this working directory, including cleanup after Job exit.
import { copyFile, mkdtemp, readdir, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { pathToFileURL } from "node:url";

// A data: module cannot resolve relative imports: point an asset's imports of
// its sibling assets at the files beside it.
export function linkedAssetSource(source, assetPath) {
  return source.replace(/(\bfrom\s*)"\.\/([\w-]+\.js)"/g,
    (_, keyword, name) => `${keyword}${JSON.stringify(pathToFileURL(join(dirname(assetPath), name)).href)}`);
}

export async function assetModules(assetRoot, overrides = {}) {
  const directory = await mkdtemp(join(process.env.NAMISYNC_TEST_ASSET_WORK, "modules-"));
  await writeFile(join(directory, "package.json"), '{"type":"module"}');
  for (const name of await readdir(assetRoot)) {
    if (name.endsWith(".js")) await copyFile(join(assetRoot, name), join(directory, name));
  }
  for (const [name, source] of Object.entries(overrides)) await writeFile(join(directory, name), source);
  const url = (name) => pathToFileURL(join(directory, name)).href;
  return { url, load: (name) => import(url(name)) };
}
