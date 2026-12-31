package main

import "context"

func apply(ctx context.Context, s Switch) error {
	paint(s.Tmux, s.Palette)
	paint(s.Foot, append(s.Palette, s.Tail...))
	return finish(s)
}
