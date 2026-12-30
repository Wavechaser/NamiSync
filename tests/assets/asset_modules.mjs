// Native ESM graphs keep production import declarations intact. The Python
// probe runner owns this working directory, including cleanup after Job exit.
import { copyFile, mkdtemp, readdir, readFile, writeFile } from "node:fs/promises";
import { dirname, join } from "node:path";
import { pathToFileURL } from "node:url";

export const settingsStub = `
  export const installSetupDefaults = () => ({ open() {} });
  export const installNotifications = () => ({ open() {} });`;

// A data: module cannot resolve relative imports: point an asset's imports of
// its sibling assets at the files beside it.
export function linkedAssetSource(source, assetPath) {
  return source.replace(/(\bfrom\s*)"\.\/([\w-]+\.js)"/g,
    (_, keyword, name) => `${keyword}${JSON.stringify(pathToFileURL(join(dirname(assetPath), name)).href)}`);
}

// Use the callbacks and readers this app composed. Only races that need
// access inside the factory patch it, once per app in the flow matrix.
export async function reviewProbeAssets(assetRoot, shell, races = "") {
  const app = await readFile(join(assetRoot, "app.js"), "utf8");
  if (!races) return { "app.js": app + `\nexport const reviewProbe = { ${shell} };` };
  const commands = await readFile(join(assetRoot, "review_commands.js"), "utf8");
  return {
    "review_commands.js": commands.replace(/^  return \{$/m, `  return {\n    probe: { ${races} },`),
    "app.js": app.replace("} = createReviewCommands({", "  probe: reviewHooks,\n} = createReviewCommands({")
      + `\nexport const reviewProbe = { ...reviewHooks, ${shell} };`,
  };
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
