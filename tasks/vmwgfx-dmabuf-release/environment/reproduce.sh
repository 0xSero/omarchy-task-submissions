#!/bin/bash
set -eu
cd "$(dirname "$0")"
work=$(mktemp -d)
trap 'rm -rf "$work"' EXIT
g++ -std=c++17 -Wall -Wextra -Werror src/LinuxDMABUF.cpp src/demo.cpp -o "$work/reproduce"
"$work/reproduce"
