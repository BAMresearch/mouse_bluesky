#!/bin/bash

scriptdir="/home/ws8665-epics/code/areaDetector/ADEiger/iocs/eigerIOC/iocBoot/iocEiger1"
cd "$scriptdir"
 ../../../eigerIOC/bin/linux-x86_64/eigerDetectorApp st.cmd
