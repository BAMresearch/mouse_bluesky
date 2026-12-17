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
- [Before starting the queue again](#before-starting-the-queue-again)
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

## Before starting the queue again

Do this check whenever you have ventilated or used interactive mode, or when the
queue stopped after a failure. Applying a configuration and measuring are two
separate items in the queue. If the queue stopped between the two, the
measurement is now first in line, without its configuration.

A measurement refuses to start, with a `ConfigNotAppliedError`, when its
configuration was not the last one applied, when applying it failed, or when one of
its motors was sent elsewhere since, for example by a vacuum plan. Nothing is
measured then. The check below avoids that.

Look at the first item:

```bash
qserver queue item get front
```

- If its name is `apply_config`, the configuration is set before the measurement.
  Start the queue.
- If its name is `measure_yzstage`, first put its configuration back in front of
  it. Use the `config_id` shown with that item in place of 123:

  ```bash
  qserver queue add plan front '{"name": "apply_config", "kwargs": {"config_id": 123, "config_root": "/home/ws8665-epics/data/configurations"}}'
  ```

  If the item also shows `config_overrides`, as in a
  [triangulation](operations.md#triangulation-protocol) series, add those values to
  the `kwargs`, for example `"detx": 185.0, "beam_stop_out": True`. Write `True` with a capital T.
- If it is anything else, such as `evacuate` or `ventilate`, find out why it is
  still there before starting.

When the queue is set to continue after failures (`ignore_failures` in
`qserver status`), a refused measurement is skipped and the queue goes on with the
next item. Look in the history for measurements that have to be repeated.

## Adding measurements

1. Enter the measurements in `Logbook_MOUSE.xlsx`. Only rows with
   `converttoscript` set to 1 are used, so set it to 1 for the new rows and to
   something else, such as 0, for rows that are already in the queue or measured.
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

   Run it once. Each time adds all selected rows again, also those that are
   already in the queue.
4. If the queue is idle, start it with `qserver queue start`.

## Changing samples: ventilating and evacuating

```bash
qserver queue stop
# Wait until qserver status shows idle.
./ventilate.sh
# Wait for ventilation to finish (see below), then change the samples.
./evacuate.sh
# Wait for evacuation to finish (see below).
qserver queue item get front  # see "Before starting the queue again"
qserver queue start
```

The scripts return to the prompt straight away, long before the chamber is ready.
Ventilating or evacuating is finished when all three are true:

1. `qserver status` shows `idle`;
2. the plan ended without errors: it is the last plan in the history, with
   `'exit_status': 'completed'`. See `qserver history get | tail -n 30`, or the
   `bluesky_RE` screen;
3. the pressure has reached its target. It is printed in the `bluesky_RE` screen:

| Plan | Finished when the pressure is | Gives up after |
|---|---|---|
| ventilate | 900 or more | 10 min |
| evacuate | 1 or less | 30 min |

`idle` alone is not enough, because the queue also becomes idle when the plan
fails. If any of the three is not true, do not open the chamber or start the queue;
find out why first. The queue may or may not still hold the failed plan,
so look at the first item. See [Vacuum plans](operations.md#vacuum-plans).

Both plans try to close the source shutters first, but continue with a warning if
they cannot confirm it. Safety rests on the shutters' interlocks, so follow the
laboratory's own rules for opening the chamber.

`./ventilate.sh` and `./evacuate.sh` **start at once** and stop the queue when they
are done. The queue does not have to be empty: waiting measurements keep their
order. If the queue is not idle, the scripts refuse and change nothing.

> [!WARNING]
> Do not type `qserver queue start` after `./ventilate.sh`. It would start the
> waiting measurements with the chamber vented. Evacuate first.

You can also run both plans from [interactive mode](#interactive-mode-finding-sample-positions),
through the Run Engine:

```python
RE(ventilate())
# Change the samples when it has finished.
RE(evacuate())
```

There the prompt comes back only when the plan has ended, and a failure is shown as
an error. An error means the same as above: do not open the chamber or start the
queue, but find out why first. These commands do not touch the queue.

Both plans close the shutters and move the detector away, so start again from
[step 1](#1-set-up-the-instrument) if you continue with an alignment.

To ventilate at the end of a series, for example overnight, add it to the back of
the queue instead:

```bash
./ventilate.sh --enqueue-only
```

This adds no stop after it, so ventilating has to stay the last item. Measurements
added behind it would run with the chamber vented.

## Interactive mode: finding sample positions

Interactive mode is a Python session in the same environment as the Run Engine.

### Going interactive

```bash
qserver queue stop
# Wait until qserver status shows idle.
qserver-console
```

### 1. Set up the instrument

```python
RE(prepare_alignment())
```

When it is done, the **shutter is open** and you can scan. The plan:

1. checks that the source has at least 90% of its power, and stops if not;
2. closes the shutters of both sources;
3. applies the alignment configuration, with the beamstop out. It does not move the
   y/z sample stage;
4. sets the detector exposure time to 1 s per point, to keep the scan quick;
5. sets the region of interest (ROI) of the detector, the region whose total counts
   the scans plot, to the area around the direct beam. Grazing-incidence work may
   have left it elsewhere;
6. opens the shutter.

Align with the source that you are going to measure with. The configuration puts
that source in place:

| Source | Configuration | Command |
|---|---|---|
| copper | 123 | `RE(prepare_alignment())` |
| molybdenum | probably 223; to be confirmed once the source is back | `RE(prepare_alignment(223))` |

Configuration 123 is recommended for alignment with copper. It has a lot of flux,
so scans are fast, and a large beam, so you are more likely to see the sample or its
holder partly shading the beam.

The exposure time and the region can be changed, for example:

```python
RE(prepare_alignment(123, exposure_time=0.5, roi=(400, 300, 200, 200)))
```

The region is given in pixels, as (min x, min y, size x, size y).

### 2. Scan a sample motor

The sample stage has two motors to scan: `sample_stage_yz.y` (horizontal) and
`sample_stage_yz.z`:

```python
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

After the scan, `bec.peaks` holds its statistics, such as the midpoint between the two
flanks:

```python
bec.peaks['cen']['eiger_roistat1_1_total']
```

This works for a peak and for a dip. The centre of mass, `com`, only suits peaks.

**Scans with a fit.** These set the exposure themselves and fit the result. They
are called without `RE(...)`:

```python
result = capillary_scan(sample_stage_yz.y, -30, -20, 21, 1.0, plot=True)
result.fit_success, result.fit_center, result.fit_message
```

With `plot=True`, the plot shows the data as dots, the fit as a red line and the
starting guess of the fit in grey. The fit is updated during the scan.

`fit_success` is false when the fit does not follow the data or puts the centre
outside the scan; `fit_message` then says why.

The last two numbers in the call are the number of points and the exposure time in seconds.
`peak_scan`, `valley_scan` and `edge_scan` work the same way. Check the fit against
the data before using its result. See the
[README](../README.md#mouse_bluesky-interactive-scans).

### 3. Close the shutter and return to the queue

```python
RE(finish_alignment())
```

This closes the shutters and applies the configuration again, which brings the
beamstop back. After an alignment with molybdenum, give the same configuration
number as at the start, for example `RE(finish_alignment(223))`.

Then leave with **Ctrl-D** and confirm with `y` or Enter. **Do not type `quit()`.**
Before you start the queue, look at its first item; see
[Before starting the queue again](#before-starting-the-queue-again).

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
can follow them in the `bluesky_RE` screen. This takes about 10 s. Before going on,
check that they finished without errors and that `qserver status` shows
`worker_environment_exists` as true.

Items that were in the queue before the restart are still there. See
[Before starting the queue again](#before-starting-the-queue-again).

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

Restart the Eiger IOC after every power cycle of the detector. The steps still have
to be written down here.
