#!/bin/sh
set -eu

cat > /app/apply.go <<'GO'
package main

import (
	"context"
	"sync"
)

func apply(ctx context.Context, s Switch) error {
	frames := make(map[string][]byte)
	for _, path := range s.Tmux {
		frames[path] = s.Palette
	}
	foot := append(s.Palette, s.Tail...)
	for _, path := range s.Foot {
		frames[path] = foot
	}
	var pending sync.WaitGroup
	for path, frame := range frames {
		pending.Add(1)
		go func(path string, data []byte) {
			defer pending.Done()
			paint(ctx, path, data)
		}(path, frame)
	}
	pending.Wait()
	return finish(s)
}
GO

cat > /app/paint.go <<'GO'
package main

import (
	"context"
	"syscall"
	"time"
)

// The descriptor belongs to this switch. Never change another process's
// file flags or turn flow control back on behind the user's back.
func paint(ctx context.Context, path string, frame []byte) {
	flags := syscall.O_WRONLY | syscall.O_NONBLOCK | syscall.O_NOCTTY | syscall.O_CLOEXEC
	fd, err := syscall.Open(path, flags, 0)
	if err != nil {
		return
	}
	defer syscall.Close(fd)
	for len(frame) > 0 && ctx.Err() == nil {
		n, err := syscall.Write(fd, frame)
		if n > 0 {
			frame = frame[n:]
		}
		switch err {
		case syscall.EINTR:
			continue
		case nil:
			if n > 0 {
				continue
			}
		case syscall.EAGAIN:
		default:
			return // e.g. the master was closed while the pane was busy
		}
		select {
		case <-ctx.Done():
			return
		case <-time.After(2 * time.Millisecond):
		}
	}
}
GO
