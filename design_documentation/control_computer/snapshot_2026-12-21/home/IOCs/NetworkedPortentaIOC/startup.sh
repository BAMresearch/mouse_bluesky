#!/bin/sh
scriptdir="$(dirname "$(readlink -f "$0")")"
cd "$scriptdir"
../.ioc-env/bin/python3.11 NetworkedPortentaIOC.py --host 172.17.1.124 --port 1111 --prefix portenta: --list-pvs
