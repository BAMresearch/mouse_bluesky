#!/bin/sh
scriptdir="$(dirname "$(readlink -f "$0")")"
cd "$scriptdir"
../.ioc-env/bin/python3.11 ../MOUSEModbusDevices/src/Genix_IOC.py --host 172.17.1.3 --port 502 --unit-id 1 --prefix source_cu: --list-pvs
