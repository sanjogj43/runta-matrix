"""Sample harness. Real runtime, mock agent. Same contract as node/agent.js."""
import asyncio, http.client, json, os, sqlite3, ssl, subprocess, sys  # noqa: E401,F401

here = os.path.dirname(os.path.abspath(__file__))
shell = subprocess.run(["/bin/sh", "-c", "cat /task/id; env"],
                       capture_output=True, text=True, check=True).stdout
shell_task, *env = shell.strip().split("\n")
with open("/task/scratch", "w") as f:
    f.write("written by python harness")
print("READY " + json.dumps({
    "harness": "python",
    "version": open(f"{here}/VERSION").read().strip(),
    "task": open("/task/id").read().strip(), "shellTask": shell_task, "env": env,
}), flush=True)
sys.stdin.read()
