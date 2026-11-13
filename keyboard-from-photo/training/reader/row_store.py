"""Training rows every data worker reads from one file, instead of each holding its own copy.

On macOS (and wherever workers are spawned) every DataLoader worker unpickles its own copy of the datasets, rows
and all: t8's eight workers held 1.7-5 GB each, most of it the same rows eight times. A RowStore writes the rows
once (each row pickled, end to end, with their offsets) and maps the file read-only: the pages are the OS's file
cache, shared by every process, and a worker unpickles a row only when it draws it. It pickles as its path, so a
spawned worker opens the file again rather than receiving the rows.

    store = RowStore.write(rows, folder / "main")      # a list of rows (dicts, numpy arrays inside are fine)
    store[i], len(store), iter(store)                  # as the list was
"""

import pickle
from collections.abc import Sequence
from pathlib import Path

import numpy as np


class RowStore(Sequence):
    def __init__(self, path):
        self.path = Path(path)
        self._open()

    def _open(self):
        self.offsets = np.load(self.path.with_suffix(".offsets.npy"))
        size = int(self.offsets[-1])
        self.data = np.memmap(self.path.with_suffix(".rows"), np.uint8, "r", shape=(size,)) if size else np.zeros(0, np.uint8)

    @classmethod
    def write(cls, rows, path):
        """The rows written to path.rows and path.offsets.npy, mapped."""
        path = Path(path)
        path.parent.mkdir(parents=True, exist_ok=True)
        offsets = [0]
        with open(path.with_suffix(".rows"), "wb") as f:
            for row in rows:
                blob = pickle.dumps(row, protocol=pickle.HIGHEST_PROTOCOL)
                f.write(blob)
                offsets.append(offsets[-1] + len(blob))
        np.save(path.with_suffix(".offsets.npy"), np.asarray(offsets, np.int64))
        return cls(path)

    def __len__(self):
        return len(self.offsets) - 1

    def __getitem__(self, i):
        if isinstance(i, slice):
            return [self[j] for j in range(*i.indices(len(self)))]
        if i < 0:
            i += len(self)
        if not 0 <= i < len(self):
            raise IndexError(i)
        return pickle.loads(self.data[self.offsets[i]:self.offsets[i + 1]].tobytes())

    def __getstate__(self):                                  # a worker gets the path, not the rows
        return {"path": str(self.path)}

    def __setstate__(self, state):
        self.path = Path(state["path"])
        self._open()
