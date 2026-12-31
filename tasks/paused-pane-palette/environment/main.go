// The compositor and the deadline source are represented by a line protocol.
package main

import (
	"bufio"
	"context"
	"encoding/json"
	"fmt"
	"os"
	"os/exec"
)

type Switch struct {
	Name          string
	Light         bool
	Tmux, Foot    []string
	Palette, Tail []byte // base64 in JSON
}

func finish(s Switch) error {
	pair := "15;0"
	if s.Light {
		pair = "0;15"
	}
	if err := exec.Command("tmux", "-S", os.Getenv("THEME_SOCKET"),
		"set-environment", "-g", "COLORFGBG", pair).Run(); err != nil {
		return err
	}
	return exec.Command(os.Getenv("THEME_HOOK"), s.Name).Run()
}

func run(ctx context.Context, s Switch, done chan struct{}) {
	defer close(done)
	state := "ok"
	if err := apply(ctx, s); err != nil {
		state = "error"
	}
	fmt.Println(state, s.Name)
}

func main() {
	input := bufio.NewScanner(os.Stdin)
	input.Buffer(nil, 4<<20)
	var stop context.CancelFunc
	var done chan struct{}
	for input.Scan() {
		if input.Text() == "expire" {
			if stop != nil {
				stop()
			}
			continue
		}
		if done != nil {
			<-done
			stop()
		}
		var s Switch
		if err := json.Unmarshal(input.Bytes(), &s); err != nil {
			panic(err)
		}
		ctx, cancel := context.WithCancel(context.Background())
		stop, done = cancel, make(chan struct{})
		go run(ctx, s, done)
	}
	if done != nil {
		<-done
		stop()
	}
}
