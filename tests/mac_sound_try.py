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
p = subprocess.Popen([sys.executable, "-m", "emporio.mac_sound"], stdout=subprocess.PIPE, stderr=subprocess.PIPE)
time.sleep(2); a = subprocess.Popen(["afplay", "/tmp/t.wav"]); got = []
def rd():
    while True:
        h = p.stdout.read(M.HEADER.size)
        if len(h) < M.HEADER.size: return
        m, when, rate, ch, n = M.HEADER.unpack(h); d = np.frombuffer(p.stdout.read(4*ch*n), "<f4"); got.append((when, time.monotonic(), rate, ch, n, float(np.abs(d).max())))
th = threading.Thread(target=rd, daemon=True); th.start(); time.sleep(9)
say("alive", p.poll(), "blocks", len(got), "first", got[:2], "peak", max((g[5] for g in got), default=None), "lag", np.median([g[1]-g[0] for g in got]) if got else None, "span", sum(g[4]/g[2] for g in got), "afplay", a.poll())
p.terminate(); say("stderr", p.stderr.read().decode()[-1500:])
