package main

import "os"

func paint(paths []string, frame []byte) {
	sent := map[string]bool{}
	for _, path := range paths {
		if !sent[path] {
			sent[path] = true
			_ = os.WriteFile(path, frame, 0)
		}
	}
}
