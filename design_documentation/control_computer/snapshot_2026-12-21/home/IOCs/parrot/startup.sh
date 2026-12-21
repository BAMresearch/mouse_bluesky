#!/bin/sh
scriptdir="$(dirname "$(readlink -f "$0")")"
cd "$scriptdir"
.parrot_env/bin/python3.11 -m parrot --list-pvs
