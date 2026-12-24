"""What this Mac is playing, as numbers: the song Emporio has to ignore.

macOS can hand an app a copy of the sound on its way to the speakers (a "process tap",
macOS 14.2 and up). It asks you once, for "System Audio Recording". Nothing is saved or
sent anywhere: the sound is only compared with what the microphone hears, then forgotten.

It runs as its own small process (python -m emporio.mac_sound). It talks to low-level parts
of macOS, so if anything there ever goes wrong, Emporio himself doesn't notice.
Out come blocks: a header (HEADER) and then the samples, 32-bit floats, left/right in turn.
"""

from __future__ import annotations

import ctypes
import ctypes.util
import os
import platform
import plistlib
import queue
import struct
import sys
import time

HEADER = struct.Struct("<4sdfII")  # mark, when (s, the clock of time.monotonic), rate, channels, frames
MARK = b"EMPS"
_AGGREGATE = "Emporio listening"


def supported() -> bool:
    if sys.platform != "darwin":
        return False
    try:
        version = tuple(int(n) for n in platform.mac_ver()[0].split(".")[:2])
    except ValueError:
        return False
    return version >= (14, 2)


class _TimeStamp(ctypes.Structure):
    _fields_ = [("sample", ctypes.c_double), ("host", ctypes.c_uint64), ("scalar", ctypes.c_double),
                ("word", ctypes.c_uint64), ("smpte", ctypes.c_uint8 * 24), ("flags", ctypes.c_uint32),
                ("reserved", ctypes.c_uint32)]


class _Buffer(ctypes.Structure):
    _fields_ = [("channels", ctypes.c_uint32), ("size", ctypes.c_uint32), ("data", ctypes.c_void_p)]


class _BufferList(ctypes.Structure):
    _fields_ = [("count", ctypes.c_uint32), ("buffers", _Buffer * 1)]


class _Address(ctypes.Structure):
    _fields_ = [("selector", ctypes.c_uint32), ("scope", ctypes.c_uint32), ("element", ctypes.c_uint32)]


_IO_PROC = ctypes.CFUNCTYPE(ctypes.c_int32, ctypes.c_uint32, ctypes.POINTER(_TimeStamp),
                            ctypes.POINTER(_BufferList), ctypes.POINTER(_TimeStamp), ctypes.c_void_p,
                            ctypes.POINTER(_TimeStamp), ctypes.c_void_p)


def _code(name: str) -> int:
    return int.from_bytes(name.encode(), "big")


def _check(status: int, what: str) -> None:
    if status:
        raise OSError(f"{what} failed ({status})")


class SystemSound:
    """A copy of everything this Mac plays. blocks gets (when, samples as bytes, channels)."""

    def __init__(self) -> None:
        import objc
        from Foundation import NSData, NSPropertyListSerialization

        self._ca = ca = ctypes.CDLL("/System/Library/Frameworks/CoreAudio.framework/CoreAudio")
        u32, ptr = ctypes.c_uint32, ctypes.c_void_p
        ca.AudioHardwareCreateProcessTap.argtypes = [ptr, ctypes.POINTER(u32)]
        ca.AudioHardwareDestroyProcessTap.argtypes = [u32]
        ca.AudioHardwareCreateAggregateDevice.argtypes = [ptr, ctypes.POINTER(u32)]
        ca.AudioHardwareDestroyAggregateDevice.argtypes = [u32]
        ca.AudioObjectGetPropertyData.argtypes = [u32, ctypes.POINTER(_Address), u32, ptr, ctypes.POINTER(u32), ptr]
        ca.AudioDeviceCreateIOProcID.argtypes = [u32, _IO_PROC, ptr, ctypes.POINTER(ptr)]
        ca.AudioDeviceDestroyIOProcID.argtypes = [u32, ptr]
        ca.AudioDeviceStart.argtypes = ca.AudioDeviceStop.argtypes = [u32, ptr]

        self.blocks: queue.Queue[tuple[float, bytes, int]] = queue.Queue(maxsize=400)
        self._tap, self._device, self._proc = u32(0), u32(0), ptr()
        self._callback = _IO_PROC(self._io)  # kept: macOS calls it for as long as this lives

        class _Timebase(ctypes.Structure):
            _fields_ = [("numer", u32), ("denom", u32)]

        base = _Timebase()
        ctypes.CDLL(ctypes.util.find_library("c")).mach_timebase_info(ctypes.byref(base))
        self._tick = base.numer / base.denom * 1e-9

        try:
            tap = objc.lookUpClass("CATapDescription").alloc().initStereoGlobalTapButExcludeProcesses_([])
            tap.setName_(_AGGREGATE)
            tap.setPrivate_(True)
            _check(ca.AudioHardwareCreateProcessTap(objc.pyobjc_id(tap), ctypes.byref(self._tap)), "The sound tap")
            # Only the tap, no real device in it: adding headphones here would switch
            # them to their low-quality call mode.
            recipe = plistlib.dumps({
                "uid": f"{_AGGREGATE} {os.getpid()}", "name": _AGGREGATE, "private": True,
                "stacked": False, "tapautostart": False, "subdevices": [],
                "taps": [{"uid": str(tap.UUID().UUIDString()), "drift": True}],
            })
            data = NSData.dataWithBytes_length_(recipe, len(recipe))
            plist = NSPropertyListSerialization.propertyListWithData_options_format_error_(data, 0, None, None)[0]
            _check(ca.AudioHardwareCreateAggregateDevice(objc.pyobjc_id(plist), ctypes.byref(self._device)),
                   "The listening device")
            self.rate = self._sample_rate()
            _check(ca.AudioDeviceCreateIOProcID(self._device, self._callback, None, ctypes.byref(self._proc)),
                   "Connecting to the sound")
            _check(ca.AudioDeviceStart(self._device, self._proc), "Starting the sound")
        except BaseException:
            self.close()
            raise

    def _sample_rate(self) -> float:
        rate, size = ctypes.c_double(0), ctypes.c_uint32(8)
        address = _Address(_code("nsrt"), _code("glob"), 0)
        status = self._ca.AudioObjectGetPropertyData(self._device, ctypes.byref(address), 0, None,
                                                     ctypes.byref(size), ctypes.byref(rate))
        return rate.value if not status and rate.value > 0 else 48000.0

    def _io(self, device, now, sound, when, out, out_when, context) -> int:  # macOS's audio thread
        try:
            buf = sound.contents.buffers[0]
            if sound.contents.count and buf.data and buf.size:
                host = when.contents.host if when.contents.flags & 2 else now.contents.host
                self.blocks.put_nowait((host * self._tick, ctypes.string_at(buf.data, buf.size), buf.channels))
        except Exception:
            pass  # a lost block is a moment of song he can't ignore, nothing worse
        return 0

    def close(self) -> None:
        if self._proc:
            self._ca.AudioDeviceStop(self._device, self._proc)
            self._ca.AudioDeviceDestroyIOProcID(self._device, self._proc)
            self._proc = ctypes.c_void_p()
        if self._device.value:
            self._ca.AudioHardwareDestroyAggregateDevice(self._device)
            self._device.value = 0
        if self._tap.value:
            self._ca.AudioHardwareDestroyProcessTap(self._tap)
            self._tap.value = 0


def main() -> int:
    if not supported():
        print("This needs macOS 14.2 or newer.", file=sys.stderr)
        return 3
    out = sys.stdout.buffer
    sound = SystemSound()
    checked = time.monotonic()
    try:
        while True:
            try:
                when, samples, channels = sound.blocks.get(timeout=2.0)
            except queue.Empty:
                if os.getppid() == 1:
                    return 0  # Emporio is gone
                continue
            if time.monotonic() - checked > 2.0:  # other headphones or speakers: maybe another rate
                checked, sound.rate = time.monotonic(), sound._sample_rate()
            out.write(HEADER.pack(MARK, when, sound.rate, channels, len(samples) // (4 * channels)) + samples)
            out.flush()
    except (BrokenPipeError, KeyboardInterrupt):
        return 0
    finally:
        sound.close()


if __name__ == "__main__":
    code = main()
    try:
        sys.stdout.close()
    except OSError:
        pass
    os._exit(code)
