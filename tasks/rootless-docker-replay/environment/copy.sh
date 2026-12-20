#!/bin/bash
set -eu
mkdir -p -- "$2"
cp -R -- "$1/"* "$2/"
