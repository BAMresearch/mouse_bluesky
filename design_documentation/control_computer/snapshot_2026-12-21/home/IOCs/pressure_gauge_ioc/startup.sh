#!/bin/sh
scriptdir="$(dirname "$(readlink -f "$0")")"
cd "$scriptdir"
../.ioc-env/bin/python3.11 pressure_IOC.py --host 172.17.1.14 --port 4012 --prefix pressure_gauge: --list-pvs
