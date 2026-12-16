# Operator guide

How to run the MOUSE day to day with Bluesky: check on the queue, add
measurements, change samples, and find a sample position by hand. For how the
plans behave in detail, see [Operations](operations.md).

Commands in `bash` blocks go in a terminal on the instrument PC, with the
virtual environment active:

```bash
cd ~/code/mouse_bluesky
. .venv/bin/activate  # don't forget the leading "."
```

Commands in `python` blocks go in [interactive mode](#interactive-mode-finding-sample-positions).

## Contents

- [How it fits together](#how-it-fits-together)
- [The queue](#the-queue)
- [Adding measurements](#adding-measurements)
- [Changing samples: ventilating and evacuating](#changing-samples-ventilating-and-evacuating)
- [Interactive mode: finding sample positions](#interactive-mode-finding-sample-positions)
- [Maintenance](#maintenance)

## How it fits together

- The **Run Engine** runs the measurement plans. It lives in a `screen` session
  called `bluesky_RE`.
- The **queue server** holds the list of measurements and passes them to the Run
  Engine one by one. You control it with `qserver` commands.

The queue is either running or idle. Interactive mode, ventilating and
evacuating all need an idle queue.

To watch the Run Engine at work, open its screen from any terminal:

```bash
screen -d -r bluesky_RE
```

Leave it again with Ctrl-A, then D. Do not press Ctrl-C there: it can interrupt
the Run Engine. If the screen does not exist or nothing is running in it, see
[Starting the Run Engine](#starting-the-run-engine).

## The queue

**See what it is doing:**

```bash
qserver status
```

While measurements run, the status shows `executing_queue` and `running`. When
nothing is happening, it shows `idle`. It also gives the number of plans still in
the queue and the number in the history.

**Start and stop:**

```bash
qserver queue start
qserver queue stop
```

Stopping does not interrupt the current plan: the queue finishes it and then
stops. Repeat `qserver status` until it shows `idle`. The remaining items stay in
the queue until the next start.

## Adding measurements

1. Enter the measurements in `Logbook_MOUSE.xlsx`.
2. Validate them:

   ```bash
   ./validate.sh
   ```

   If something is wrong, look at the messages at the end. Check the proposal
   numbers, the sample compositions and the volume fractions first.
3. When validation passes, add them to the queue:

   ```bash
   ./enqueue.sh                # at the back of the queue
   ./enqueue_with_priority.sh  # or at the front, for urgent samples
   ```

4. If the queue is idle, start it with `qserver queue start`.

## Changing samples: ventilating and evacuating

```bash
qserver queue stop
# Wait until qserver status shows idle.
./ventilate.sh
# Wait for ventilation to finish, then change the samples.
./evacuate.sh
# Wait for evacuation to finish, then continue the measurements.
qserver queue start
```

`./ventilate.sh` and `./evacuate.sh` **start at once** and stop the queue when they
are done. The queue does not have to be empty: waiting measurements keep their
order. If the queue is not idle, the scripts refuse and change nothing.

> [!WARNING]
> Do not type `qserver queue start` after `./ventilate.sh`. It would start the
> waiting measurements with the chamber vented. Evacuate first.

To ventilate at the end of a series, for example overnight, add it to the back of
the queue instead:

```bash
./ventilate.sh --enqueue-only
```

If ventilating or evacuating fails, find out why before starting the queue again:
the next start retries the failed plan. See
[Vacuum plans](operations.md#vacuum-plans).

## Interactive mode: finding sample positions

Interactive mode is a Python session in the same environment as the Run Engine.

### Going interactive

```bash
qserver queue stop
# Wait until qserver status shows idle.
qserver-console
```

### 1. Apply configuration 123

```python
RE(apply_config(config_id=123, config_root='/home/ws8665-epics/data/configurations'))
```

This moves the motors and the beamstop to the positions of that configuration, if
they are not there yet. It does not move the sample stage.

Configuration 123 is recommended for alignment. It has a lot of flux, so scans are
fast, and a large beam, so you are more likely to see the sample or its holder
partly shading the beam.

### 2. Move the beamstop out

```python
beam_stop.move_out()
```

To bring it back, apply the configuration again. Do not rely on
`beam_stop.move_in()`: if `move_out()` was called twice, `move_in()` leaves the
beamstop out.

### 3. Check the detector region

The scans plot the total counts in one region of interest (ROI) of the detector.
After grazing-incidence work, this region may be wrong for configuration 123. Set
it from a second terminal:

```bash
caproto-put eiger:ROIStat1:1:MinX 400 eiger:ROIStat1:1:MinY 300
caproto-put eiger:ROIStat1:1:SizeX 200 eiger:ROIStat1:1:SizeY 200
```

### 4. Open the shutter

Use the line for the source that is in place:

```python
RE(bps.mv(cu_generator.shutter, 1))  # copper
RE(bps.mv(mo_generator.shutter, 1))  # molybdenum
```

### 5. Scan a sample motor

The sample stage has two motors to scan: `sample_stage_yz.y` (horizontal) and
`sample_stage_yz.z`. Use a short exposure of 1 s per point to keep the scan quick:

```python
RE(ad_configure_exposure(eiger, exposure_time=1))
RE(scan([eiger], sample_stage_yz.y, -30, -20, 21), [bec])
```

| Argument | Meaning |
|---|---|
| `[eiger]` | count with the Eiger detector |
| `sample_stage_yz.y` | the motor to scan |
| `-30` | start position in mm (absolute); the y stage runs from -70 to 70 mm |
| `-20` | end position in mm (absolute) |
| `21` | number of points, both ends included; here 0.5 mm apart |
| `[bec]` | show the data as a live table and a live plot |

Always scan in the positive direction, from the lower to the higher position.
This avoids backlash, and with it unnecessary motor movements, so the scan is
faster.

The plot shows the detector counts in the region against the motor position. A dip
means that something, the sample or its holder, is shading the beam.

**Scans with a fit.** These set the exposure themselves and fit the result. They
are called without `RE(...)`:

```python
result = capillary_scan(sample_stage_yz.y, -30, -20, 21, 1.0, plot=True)
result.fit_center
```

The last two numbers are the number of points and the exposure time in seconds.
`peak_scan`, `valley_scan` and `edge_scan` work the same way. Check the fit against
the data before using its result. See the
[README](../README.md#mouse_bluesky-interactive-scans).

### 6. Close the shutter and return to the queue

Close the shutter that you opened:

```python
RE(bps.mv(cu_generator.shutter, 0))  # copper
RE(bps.mv(mo_generator.shutter, 0))  # molybdenum
```

Then leave with **Ctrl-D** and confirm with `y` or Enter. **Do not type `quit()`.**
After that, the queue can be started again.

## Maintenance

> [!CAUTION]
> This section is for maintenance only, not for everyday measurements.

### Starting the Run Engine

If the `bluesky_RE` screen does not exist, create it:

```bash
screen -S bluesky_RE
```

Inside the screen:

```bash
cd ~/code/mouse_bluesky
git pull  # gets the latest version of the code
. .venv/bin/activate
./start-mouse-re-manager.sh
```

Then, in another terminal, open the environment:

```bash
qserver environment open
```

The reply comes at once, but the startup scripts still run in the background; you
can follow them in the `bluesky_RE` screen. Give them about 10 s.

### Stopping the Run Engine

```bash
qserver environment close
qserver manager stop
```

The screen stays open, so the Run Engine can be started in it again.

### Clearing the queue

This removes **all** waiting items, not only the wrong ones:

```bash
qserver queue clear
```

### After a detector restart

Restart the Eiger IOC after every power cycle of the detector.
