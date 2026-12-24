"""Temporary: the finished thing on a real Mac, reported through annotations."""
import subprocess, sys, time, logging, wave, os, signal
import numpy as np
sys.path.insert(0, ".")
from emporio import echo
logging.basicConfig(level=logging.INFO)
def say(*a): print("::notice::" + " ".join(map(str, a)).replace("\n", "%0A"), flush=True)
say("check", echo.try_mac_sound())
import sounddevice as sd
d = []
def cb(i, n, t, s): d.append((t.inputBufferAdcTime - time.monotonic(), n))
with sd.InputStream(samplerate=16000, channels=1, dtype="float32", blocksize=480, callback=cb): time.sleep(2)
say("mic clock minus monotonic", np.round([x[0] for x in d[5:]][:6], 4), "spread", np.std([x[0] for x in d[5:]]), "n", len(d))
r = echo.SongRemover(); r.start(); time.sleep(3)
t = np.arange(48000 * 12) / 48000; x = (np.random.default_rng(0).standard_normal(len(t)) * 4000).clip(-30000, 30000).astype("<i2")
w = wave.open("/tmp/t.wav", "wb"); w.setparams((1, 2, 48000, len(x), "NONE", "")); w.writeframes(x.tobytes()); w.close()
p = subprocess.Popen(["afplay", "/tmp/t.wav"]); time.sleep(3)
now = time.monotonic(); a = r.played.read(now - 2, 16000); lag = now - r.played._end
say("read back", float(np.sqrt((a**2).mean())), "newest sample is", round(lag, 4), "s old; rate", r.played.rate, "clock", r.played._clock.rate)
# A pretend microphone: the same sound 60 ms later, half as loud, through the real pipeline.
start = time.monotonic(); i = 0; lv = []
while i * .03 < 8:
    due = start + (i + 1) * .03 + .02
    time.sleep(max(0, due - time.monotonic()))
    when = start + i * .03
    f = r.played.read(when - .06, 480).mean(0) * .5; t0 = time.monotonic(); o = r.clean(f, when, .1); lv.append((float((f**2).mean()), float((o**2).mean()), time.monotonic() - t0)); i += 1
z = np.array(lv[-60:]); say("removed dB", 10 * np.log10(z[:, 0].mean() / (z[:, 1].mean() + 1e-12)), "gone", r.song_gone, "ms per frame", np.median(z[:, 2]) * 1000, "max", z[:, 2].max() * 1000)
r.stop(); time.sleep(1); say("stopped", r._process.poll())
q = subprocess.Popen([sys.executable, "-c", "import subprocess,sys,time; p=subprocess.Popen([sys.executable,'-m','emporio.mac_sound'],stdout=subprocess.PIPE); print(p.pid,flush=True); time.sleep(60)"], stdout=subprocess.PIPE)
pid = int(q.stdout.readline()); time.sleep(3); q.kill(); time.sleep(3)
say("helper after Emporio dies:", subprocess.run(["ps", "-p", str(pid)], capture_output=True, text=True).stdout)
