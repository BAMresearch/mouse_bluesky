from __future__ import annotations

from pathlib import Path

import numpy as np
from bluesky.plan_stubs import mv, sleep
from bluesky.plans import (
    count,
    grid_scan,
    list_scan,
    rel_grid_scan,
    rel_list_scan,
    rel_scan,
    scan,
    scan_nd,
)

from mouse_bluesky.interactive import capillary_scan, edge_scan, peak_scan, valley_scan

# Import your plans so they are discovered by qserver.
from mouse_bluesky.plans.alignment import finish_alignment, prepare_alignment
from mouse_bluesky.plans.configure import apply_config
from mouse_bluesky.plans.processing import mark_ymd_complete
from mouse_bluesky.plans.public import measure_yzstage
from mouse_bluesky.plans.sample_scan import scan_sample_position
from mouse_bluesky.plans.vacuum import evacuate, ventilate

# specify namespace to use
ns = get_ipython().user_ns

# The Queue Server discovers plans defined in startup files via inspection.
# No further code is required; having these callables in module scope is enough.
