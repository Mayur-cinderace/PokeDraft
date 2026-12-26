// The pinned GitHub tarball ships TypeScript source only, so compile it once after install.
const { execFileSync } = require("node:child_process");
const { existsSync } = require("node:fs");
const path = require("node:path");

const root = path.dirname(require.resolve("pokemon-showdown/package.json"));
if (!existsSync(path.join(root, "dist/sim/index.js"))) {
  execFileSync(process.execPath, ["build"], { cwd: root, stdio: "inherit" });
}
