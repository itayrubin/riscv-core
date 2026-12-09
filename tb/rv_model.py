"""ctypes wrapper around the C++ reference model in model/rv32i.cpp.

Rebuilds the shared library automatically when the source is newer, so the
testbench works from a fresh clone with no extra build step.
"""

import ctypes
import pathlib
import subprocess

class Step(ctypes.Structure):
    _fields_ = [("pc", ctypes.c_uint32),
                ("instr", ctypes.c_uint32),
                ("reg_write", ctypes.c_uint32),
                ("rd", ctypes.c_uint32),
                ("result", ctypes.c_uint32)]

_ROOT = pathlib.Path(__file__).resolve().parent.parent
_SRC = _ROOT / "model" / "rv32i.cpp"
_SO = _ROOT / "model" / "librv32i.so"
_LIB = None

def _load():
    global _LIB
    if _LIB is not None:
        return _LIB
    if not _SRC.exists():
        raise FileNotFoundError(f"missing C++ model source: {_SRC}")
    if not _SO.exists() or _SO.stat().st_mtime < _SRC.stat().st_mtime:
        subprocess.run(["g++", "-O2", "-std=c++17", "-shared", "-fPIC",
                        "-o", str(_SO), str(_SRC)], check=True)
    lib = ctypes.CDLL(str(_SO))
    lib.rv_create.restype = ctypes.c_void_p
    lib.rv_create.argtypes = [ctypes.c_char_p]
    lib.rv_step.restype = None
    lib.rv_step.argtypes = [ctypes.c_void_p, ctypes.POINTER(Step)]
    lib.rv_reg.restype = ctypes.c_uint32
    lib.rv_reg.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    lib.rv_mem.restype = ctypes.c_uint32
    lib.rv_mem.argtypes = [ctypes.c_void_p, ctypes.c_uint32]
    lib.rv_destroy.restype = None
    lib.rv_destroy.argtypes = [ctypes.c_void_p]
    _LIB = lib
    return lib

class CppModel:
    """One instance of the reference machine, loaded with a hex program."""

    def __init__(self, hexfile="program.hex"):
        self._lib = _load()
        self._h = self._lib.rv_create(str(hexfile).encode())
        if not self._h:
            raise RuntimeError(f"C++ model could not open {hexfile}")

    def step(self):
        """Execute one instruction and report what it did."""
        s = Step()
        self._lib.rv_step(ctypes.c_void_p(self._h), ctypes.byref(s))
        return {'pc': s.pc, 'instr': s.instr,
                'reg_write': bool(s.reg_write), 'rd': s.rd, 'result': s.result}

    def trace(self, steps):
        return [self.step() for _ in range(steps)]

    def reg(self, i):
        return self._lib.rv_reg(ctypes.c_void_p(self._h), i)

    def mem(self, byte_addr):
        return self._lib.rv_mem(ctypes.c_void_p(self._h), byte_addr)

    def close(self):
        if self._h:
            self._lib.rv_destroy(ctypes.c_void_p(self._h))
            self._h = None

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        self.close()