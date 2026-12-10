"""Block-level writes stay private, survive restart and respect EOF."""

import os
import random
import sys
import tempfile
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))
from partydeck_d2r_blocks import BLOCK, Segments


def close(view):
    for fd in view.fds.values():
        os.close(fd)
    view.db.close()


with tempfile.TemporaryDirectory() as tmp:
    root = Path(tmp)
    data = root / "Data/data"
    data.mkdir(parents=True)
    file = data / "data.000"
    original = random.Random(12).randbytes(4 * BLOCK + 17)
    file.write_bytes(original)
    (data / "index.idx").touch()
    for name in ("j1", "j2"):
        (root / name).mkdir()
    one = Segments(data, root / "j1", "rom1")
    two = Segments(data, root / "j2", "rom1")
    path = "/data.000"
    assert list(one.ids) == [path]
    assert one.read(path, len(original), 0) == original
    one.write(path, original[:100], 0)
    assert one.db.execute("SELECT count(*) FROM blocks").fetchone() == (0,)
    one.write(path, b"abcdef", BLOCK - 3)
    assert one.db.execute("SELECT count(*) FROM blocks").fetchone() == (2,)
    ref = bytearray(original)
    ref[BLOCK - 3 : BLOCK + 3] = b"abcdef"
    rng = random.Random(72)
    for i in range(75):
        n = rng.randrange(5 * BLOCK)
        if i % 4:
            chunk = rng.randbytes(rng.randrange(1, 5000))
            one.write(path, chunk, n)
            if n > len(ref):
                ref.extend(bytes(n - len(ref)))
            ref[n : n + len(chunk)] = chunk
        else:
            one.truncate(path, n)
            ref = ref[:n] + bytes(max(0, n - len(ref)))
        assert one.read(path, 6 * BLOCK, 0) == ref
    close(one)
    reopened = Segments(data, root / "j1", "rom1")
    assert reopened.read(path, 6 * BLOCK, 0) == ref
    close(reopened)
    updated = Segments(data, root / "j1", "rom2")
    assert updated.read(path, 6 * BLOCK, 0) == original == two.read(path, 6 * BLOCK, 0)
    assert file.read_bytes() == original
    close(updated)
    close(two)
print(
    "CASC block writes, identical writes, sparse growth, truncate, restart, source change and player isolation OK"
)
