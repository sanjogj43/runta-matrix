// Sample harness. Real runtime, mock agent: it boots, loads dependencies,
// reads the task, runs one shell command in the task image, and reports READY.
const fs = require("fs"), path = require("path");
const { execFileSync } = require("child_process");
for (let i = 0; i < 200; i++) require(path.join(__dirname, "node_modules", `dep${i}`));
const shell = execFileSync("/bin/sh", ["-c", "cat /task/id; env"], { encoding: "utf8" });
const [shellTask, ...env] = shell.trim().split("\n");
fs.writeFileSync("/task/scratch", "written by node harness");
console.log("READY " + JSON.stringify({
  harness: "node",
  version: fs.readFileSync(path.join(__dirname, "VERSION"), "utf8").trim(),
  task: fs.readFileSync("/task/id", "utf8").trim(), shellTask, env,
}));
process.stdin.resume();
process.stdin.on("end", () => process.exit(0));
