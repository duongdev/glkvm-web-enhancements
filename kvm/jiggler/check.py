# Runs on the KVM: one jiggler tick against a fake HID, no real mouse events
import asyncio
import sys

sys.path.insert(0, sys.argv[1])
import kvmd_jiggle
from kvmd.plugins.hid import BaseHid
from kvmd.plugins.hid.otg import Plugin


class Stop(Exception):
    pass


async def sleep(seconds):
    if seconds == 1:
        raise Stop


sent = []
hid = Plugin.__new__(Plugin)
hid._BaseHid__j_schedule = []
hid._BaseHid__j_active = True
hid._BaseHid__j_activity_ts = 0
hid._BaseHid__j_interval = 0
hid._Plugin__mouse_rel = type("Rel", (), {"send_relative_event": lambda self, x, y: sent.append((x, y))})()
hid.send_mouse_relative_event = hid._send_mouse_relative_event

kvmd_jiggle.asyncio.sleep = sleep
try:
    asyncio.run(BaseHid.systask(hid))
except Stop:
    pass
assert sent == kvmd_jiggle.MOVES, sent
print("check ok")
