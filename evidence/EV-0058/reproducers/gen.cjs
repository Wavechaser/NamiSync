const fs = require("fs"); const path = require("path"); const url = require("url");
const [src, out, blockFile] = process.argv.slice(2);
let s = fs.readFileSync(src, "utf8");
const assets = url.pathToFileURL(path.dirname(src)).href;
s = s.replace(/from "\.\//g, `from "${assets}/`);
const marker = process.env.MARKER ?? "// An arrow during a pending replacement continues from its endpoint";
if (!s.includes(marker)) throw new Error("marker");
s = s.replace(marker, fs.readFileSync(blockFile, "utf8") + "\n" + marker);
fs.writeFileSync(out, s);