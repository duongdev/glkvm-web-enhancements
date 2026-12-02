"""Relative-move mouse jiggler for GLKVM, monkeypatched into kvmd.

The stock jiggler sends the last absolute KVM position, so the pointer jumps back
after you use the target's own mouse. Relative moves start where the pointer is.
"""
import asyncio
import time

from kvmd.plugins.hid import BaseHid
from kvmd.plugins.hid.otg import Plugin

MOVES = [(2, 2), (-2, -2)]  # each value: -127..127
STEP_DELAY = 0.1  # seconds between moves


# Rebuilt from the bytecode of firmware V1.10.3. The idle time is not here: see install.sh
async def systask(self):
    while True:
        if self._BaseHid__j_schedule:
            in_schedule = self._BaseHid__is_in_schedule()
            if in_schedule != self._BaseHid__j_in_schedule:
                self._BaseHid__j_in_schedule = in_schedule
                self._BaseHid__update_jiggler_active()
                await self.trigger_state()

        idle_since = self._BaseHid__j_activity_ts
        if self._BaseHid__j_active and idle_since + self._BaseHid__j_interval < int(time.monotonic()):
            for (dx, dy) in MOVES:
                self.send_mouse_relative_event(dx, dy)
                await asyncio.sleep(STEP_DELAY)

        await asyncio.sleep(1)


BaseHid.systask = systask
# Use the relative USB mouse also when the web UI is in absolute mode
Plugin._send_mouse_relative_event = lambda self, dx, dy: self._Plugin__mouse_rel.send_relative_event(dx, dy)
