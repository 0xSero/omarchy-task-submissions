CC = gcc
CFLAGS = -std=c11 -O2 -Wall -Wextra -D_POSIX_C_SOURCE=200809L

all: tui

tui: tui.c
	$(CC) $(CFLAGS) -o tui tui.c

clean:
	rm -f tui
