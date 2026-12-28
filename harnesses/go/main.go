// Sample harness. Real static binary, mock agent. Same contract as node/agent.js.
package main

import (
	_ "embed"
	"encoding/json"
	"fmt"
	"io"
	"os"
	"os/exec"
	"strings"
)

//go:embed asset.bin
var asset string

var version string

func main() {
	out, err := exec.Command("/bin/sh", "-c", "cat /task/id; env").Output()
	id, err2 := os.ReadFile("/task/id")
	err3 := os.WriteFile("/task/scratch", []byte("written by go harness"), 0o644)
	if err != nil || err2 != nil || err3 != nil || len(asset) == 0 {
		fmt.Println("FAILED", err, err2, err3)
		os.Exit(1)
	}
	lines := strings.Split(strings.TrimSpace(string(out)), "\n")
	msg, _ := json.Marshal(map[string]any{
		"harness": "go", "version": version, "task": strings.TrimSpace(string(id)),
		"shellTask": lines[0], "env": lines[1:],
	})
	fmt.Println("READY " + string(msg))
	io.Copy(io.Discard, os.Stdin)
}
