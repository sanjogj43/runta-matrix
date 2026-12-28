// MOCK: stands in for a real agent's npm dependency tree (many small files).
const fs = require("fs"), path = require("path"), crypto = require("crypto");
const out = process.argv[2];
for (let i = 0; i < 3000; i++) {
  const dir = path.join(out, `dep${i}`);
  fs.mkdirSync(dir, { recursive: true });
  let pad = "";
  for (let j = 0; pad.length < 6000; j++)
    pad += crypto.createHash("sha256").update(`${i}:${j}`).digest("hex");
  fs.writeFileSync(path.join(dir, "index.js"), `module.exports=${i};\n//${pad}\n`);
}
