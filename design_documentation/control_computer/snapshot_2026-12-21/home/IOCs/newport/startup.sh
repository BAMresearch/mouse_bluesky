#!/bin/bash
set -v
set -x
# configure and home stages
echo "resetting stages"
for i in {6..1}
do
    echo "resetting stage ""$i"
    printf "$i""RS\r\n" | nc  172.17.1.14 4007 -w 1
    printf "\r\n" | nc  172.17.1.14 4007 -w 1
    sleep 3
    echo "getting stage configuration for ""$i"
    printf "$i""PW1\r\n" | nc  172.17.1.14 4007 -w 1
    printf "$i""ZX3\r\n" | nc  172.17.1.14 4007 -w 1
    printf "$i""ZX2\r\n" | nc  172.17.1.14 4007 -w 1
    printf "$i""PW0\r\n" | nc  172.17.1.14 4007 -w 1
    sleep 3
    # saving motor configuration
    printf "$i""ZT\r\n" | nc  172.17.1.14 4007 -w 1 > "controller_parameters_""$i"".txt"
    # echo "homing stage ""$i"
    # printf "$i""OR\r\n" | nc  172.17.1.14 4007 -w 1
    # sleep 3
done


# run command
/home/ws8665-epics/synApps/synapps/support/motor-R7-3-1/modules/motorNewport/iocs/newportIOC/bin/linux-x86_64/newport st.cmd.SMC100_2
