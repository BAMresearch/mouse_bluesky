#!/bin/sh
scriptdir="$(dirname "$(readlink -f "$0")")"
cd "$scriptdir"
../.ioc-env/bin/python3.11 . --configfile ../../gi_config_inverted_zheavy.yaml --list-pvs
