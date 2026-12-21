#!/home/ws8665-epics/synApps/synapps/support/motor-R7-3-1/modules/motorIms/iocs/imsIOC/bin/linux-x86_64/ims
#
# make sure the motors are in echo mode 2:
# $ socat - TCP4:192.168.0.5:7434
# XEM=2
# ZEM=2
# <CTRL-J>
#
# In serial comm. (above) print motor Z parameters with:
# Z PR AL
#
# When the ioc is running, check availablePVs with `dbl`, for example:
# epics> dbl
# IMS:mxOffset
# IMS:mxResolution
# IMS:mzOffset
# IMS:mzResolution
# IMS:IOC:1:IMS_S
# IMS:mxDirection
# IMS:mzDirection
# IMS:mx
# IMS:mz

< /home/ws8665-epics/synApps/synapps/support/motor-R7-3-1/modules/motorIms/iocs/imsIOC/iocBoot/iocIms/envPaths

# change to the 'motor-R7-3-1/modules/motorIms/iocs/imsIOC' dir
cd "${TOP}"

# Register all support components
dbLoadDatabase "dbd/ims.dbd"
ims_registerRecordDeviceDriver pdbbase

# Motors substitutions, customize this for your motor
dbLoadTemplate "/home/ws8665-epics/synApps/spec2epics/calibrated/moxa0102030506.substitutions"

# Configure asyn communication port, first
# drvAsynIPPortConfigure(IOPortName, port, priority, disable auto-connect, no process EOS)
drvAsynIPPortConfigure("moxa02", "172.17.1.14:4002", 0, 0, 0 )
drvAsynIPPortConfigure("moxa01", "172.17.1.14:4001", 0, 0, 0 )
drvAsynIPPortConfigure("moxa03", "172.17.1.14:4003", 0, 0, 0 )
drvAsynIPPortConfigure("moxa06", "172.17.1.14:4006", 0, 0, 0 )
drvAsynIPPortConfigure("moxa05", "172.17.1.14:4005", 0, 0, 0 )

# Configure one controller per motor, each controller just has 1 axis
# motorPortName, portName, deviceName, movingPollPeriod, idlePollPeriod
ImsMDrivePlusCreateController("IMSA", "moxa01", "A", 200, 5000)
ImsMDrivePlusCreateController("IMSB", "moxa01", "B", 200, 5000)
ImsMDrivePlusCreateController("IMSC", "moxa01", "C", 200, 5000)
ImsMDrivePlusCreateController("IMSD", "moxa01", "D", 200, 5000)
ImsMDrivePlusCreateController("IMSE", "moxa02", "E", 200, 5000)
ImsMDrivePlusCreateController("IMSF", "moxa02", "F", 200, 5000)
ImsMDrivePlusCreateController("IMSG", "moxa02", "G", 200, 5000)
ImsMDrivePlusCreateController("IMSH", "moxa02", "H", 200, 5000)
ImsMDrivePlusCreateController("IMSI", "moxa03", "I", 200, 5000)
ImsMDrivePlusCreateController("IMSJ", "moxa03", "J", 200, 5000)
ImsMDrivePlusCreateController("IMSM", "moxa03", "M", 200, 5000)
ImsMDrivePlusCreateController("IMSN", "moxa03", "N", 200, 5000)
ImsMDrivePlusCreateController("IMSP", "moxa05", "P", 200, 5000)
ImsMDrivePlusCreateController("IMSQ", "moxa05", "Q", 200, 5000)
ImsMDrivePlusCreateController("IMSL", "moxa05", "L", 200, 5000)
ImsMDrivePlusCreateController("IMSU", "moxa05", "U", 200, 5000)
ImsMDrivePlusCreateController("IMSV", "moxa05", "V", 200, 5000)
ImsMDrivePlusCreateController("IMSW", "moxa06", "W", 200, 5000)

# Optional: Enable tracing
# asynSetTraceIOMask("IMSA", 0, 0)
# asynSetTraceIOMask("IMSB", 0, 0)
# asynSetTraceIOMask("IMSC", 0, 0)
# asynSetTraceIOMask("IMSD", 0, 0)
# asynSetTraceIOMask("IMSE", 0, 0)
# asynSetTraceIOMask("IMSF", 0, 0)
# asynSetTraceIOMask("IMSG", 0, 0)
# asynSetTraceIOMask("IMSH", 0, 0)
# asynSetTraceIOMask("IMSI", 0, 0)
# asynSetTraceIOMask("IMSJ", 0, 0)
# asynSetTraceIOMask("IMSM", 0, 0)
# asynSetTraceIOMask("IMSN", 0, 0)
# asynSetTraceIOMask("IMSP", 0, 0)
# asynSetTraceIOMask("IMSQ", 0, 0)
# asynSetTraceIOMask("IMSL", 0, 0)
# asynSetTraceIOMask("IMSU", 0, 0)
# asynSetTraceIOMask("IMSV", 0, 0)
# asynSetTraceIOMask("IMSW", 0, 0)
# asynSetTraceMask("IMSA", 0, 9)
# asynSetTraceMask("IMSB", 0, 9)
# asynSetTraceMask("IMSC", 0, 9)
# asynSetTraceMask("IMSD", 0, 9)
# asynSetTraceMask("IMSE", 0, 9)
# asynSetTraceMask("IMSF", 0, 9)
# asynSetTraceMask("IMSG", 0, 9)
# asynSetTraceMask("IMSH", 0, 9)
# asynSetTraceMask("IMSI", 0, 9)
# asynSetTraceMask("IMSJ", 0, 9)
# asynSetTraceMask("IMSM", 0, 9)
# asynSetTraceMask("IMSN", 0, 9)
# asynSetTraceMask("IMSP", 0, 9)
# asynSetTraceMask("IMSQ", 0, 9)
# asynSetTraceMask("IMSL", 0, 9)
# asynSetTraceMask("IMSU", 0, 9)
# asynSetTraceMask("IMSV", 0, 9)
# asynSetTraceMask("IMSW", 0, 9)

# motorUtil (allstop & alldone)
#dbLoadRecords("$(MOTOR)/db/motorUtil.db", "P=ims:")

# Initialize the IOC and start processing records
iocInit()

# motorUtil (allstop & alldone)
#motorUtilInit("ims:")
