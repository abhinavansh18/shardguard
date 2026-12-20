"""Optional local Rust footer transport. Polars remains the schema decoder."""

import os
import subprocess
from io import BytesIO
from pathlib import Path


def footer_sources(paths):
    executable = Path(__file__).resolve().parent / "target" / "footers.exe"
    request = b"".join(os.fsencode(path) + b"\0" for path in paths)
    with subprocess.Popen(
        [str(executable)], stdin=subprocess.PIPE, stdout=subprocess.PIPE
    ) as proc:
        with proc.stdin:
            proc.stdin.write(request)
        for path in paths:
            length = proc.stdout.read(4)
            size = int.from_bytes(length, "little")
            if len(length) != 4 or not 0 < size <= 8 * 1024 * 1024:
                raise ValueError(f"{path.name}: invalid or unsupported footer")
            data = proc.stdout.read(size)
            if len(data) != size:
                raise ValueError(f"{path.name}: incomplete footer")
            yield BytesIO(b"PAR1" + data + length + b"PAR1")
        if proc.wait():
            raise ValueError("Rust footer reader failed")
