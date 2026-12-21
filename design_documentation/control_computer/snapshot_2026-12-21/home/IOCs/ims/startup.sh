#!/bin/bash
set -x
scriptdir="$(dirname "$(readlink -f "$0")")"
cd "$scriptdir/../../synApps/spec2epics"
./convert.py echomode -a cfg/addressesAliases.md 4001 2
./convert.py echomode -a cfg/addressesAliases.md 4002 2
./convert.py echomode -a cfg/addressesAliases.md 4003 2
./convert.py echomode -a cfg/addressesAliases.md 4005 2
./convert.py echomode -a cfg/addressesAliases.md 4006 2
./calibrated/moxa0102030506.cmd
