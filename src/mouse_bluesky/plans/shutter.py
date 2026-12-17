from bluesky import plan_stubs as bps
from bluesky.utils import RunEngineControlException, short_uid

SHUTTER_CLOSE_TIMEOUT_S = 5
SHUTTER_SET_TIMEOUT_S = 10


def set_shutter(shutter, value, *, timeout_s=SHUTTER_SET_TIMEOUT_S):
    yield from bps.abs_set(shutter, value, wait=True, timeout=timeout_s)


def close_shutter_best_effort(shutter, name, *, timeout_s=SHUTTER_CLOSE_TIMEOUT_S):
    """Attempt a timed shutter close without hiding RunEngine interruptions.

    Ophyd refuses a request while an earlier one is pending, for example when a
    plan is aborted while the shutter opens. The close is then written directly.
    """
    group = short_uid("close_shutter")
    try:
        try:
            yield from bps.abs_set(shutter, 0, group=group, timeout=timeout_s)
        except RunEngineControlException:
            raise
        except Exception:
            shutter.put(0)
            raise
        yield from bps.wait(group=group)
    except RunEngineControlException:
        raise
    except Exception as exc:
        print(f"Warning: could not confirm {name} shutter closed: {exc}")
