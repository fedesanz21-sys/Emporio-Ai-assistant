"""Temporary: runs the sound tap on a real Mac and reports through annotations."""
import struct, subprocess, sys, time, platform, threading, wave
import numpy as np
sys.path.insert(0, ".")
from emporio import mac_sound as M
def say(*a): print("::notice::" + " ".join(map(str, a)).replace("\n", "%0A"), flush=True)
say(platform.mac_ver()[0], platform.machine(), "supported", M.supported())
try:
    import sounddevice as sd; say(sd.query_devices())
except Exception as e: say("sd", repr(e))
t = np.arange(48000 * 8) / 48000; x = (np.sin(2*np.pi*440*t) * 9000).astype("<i2")
w = wave.open("/tmp/t.wav", "wb"); w.setparams((1, 2, 48000, len(x), "NONE", "")); w.writeframes(x.tobytes()); w.close()

import plistlib
orig = plistlib.dumps
def out_uid():
    import ctypes, objc
    from Foundation import NSString
    ca = ctypes.CDLL("/System/Library/Frameworks/CoreAudio.framework/CoreAudio")
    d, n = ctypes.c_uint32(0), ctypes.c_uint32(4)
    a = M._Address(M._code("dOut"), M._code("glob"), 0)
    ca.AudioObjectGetPropertyData(1, ctypes.byref(a), 0, None, ctypes.byref(n), ctypes.byref(d))
    s, n = ctypes.c_void_p(0), ctypes.c_uint32(8); a = M._Address(M._code("uid "), M._code("glob"), 0)
    ca.AudioObjectGetPropertyData(d, ctypes.byref(a), 0, None, ctypes.byref(n), ctypes.byref(s))
    return str(objc.objc_object(c_void_p=s.value))
def variant(v):
    if v == 0: return orig
    uid = out_uid(); say("out", uid)
    def d(x):
        x = dict(x, uid=x['uid'] + str(v), subdevices=[{"uid": uid}], master=uid)
        if v == 2: x["tapautostart"] = True
        return orig(x)
    return d
for v in (0, 1, 2):
    M.plistlib.dumps = variant(v) if v else orig
    box = {}
    def make():
        try: box["s"] = M.SystemSound(); box["t"] = time.monotonic()
        except BaseException as e: box["e"] = repr(e)
    t0 = time.monotonic(); th = threading.Thread(target=make, daemon=True); th.start(); time.sleep(1)
    a = subprocess.Popen(["afplay", "/tmp/t.wav"]); th.join(12)
    if "s" not in box: say("variant", v, "never started", box, "afplay", a.poll()); continue
    s = box["s"]; time.sleep(4); b = list(s.blocks.queue)
    pk = max((float(np.abs(np.frombuffer(x[1], "<f4")).max()) for x in b), default=None)
    say("variant", v, "started after", round(box["t"] - t0, 2), "rate", s.rate, "blocks", len(b), "peak", pk, "sizes", [(round(x[0],4), len(x[1]), x[2]) for x in b[:3]], "now", time.monotonic())
    s.close(); a.kill()
