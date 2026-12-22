"""Check the bar color rules. Run from the repo root."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent / "tools"))
from colors import SIZE, chroma, from_cover, matches, repair  # noqa: E402

N = SIZE * SIZE


def cover(*parts):
    """Build a cover from (color, share) parts."""
    raw = b"".join(bytes(color) * round(N * share) for color, share in parts)
    return (raw + bytes(parts[-1][0]) * N)[:N * 3]


gray, blue, red, black = (93, 93, 93), (40, 90, 170), (184, 32, 32), (5, 5, 5)
navy = cover(((10, 30, 80), 0.6), (black, 0.4))
mono = cover((black, 0.5), ((200, 200, 200), 0.5))
accent = cover((black, 0.95), (red, 0.05))

assert not matches(gray, navy) and matches(blue, navy) and not matches(red, navy)
assert matches(gray, mono) and matches(red, accent)
fixed = from_cover(navy)
assert fixed[2] > fixed[0] and chroma(fixed) > 40 and matches(fixed, navy)
assert chroma(from_cover(mono)) == 0

# One cover gets one color, and a good color wins over a gray one.
assert repair([gray, blue, gray, red], [navy, navy, mono, None]) == [blue, blue, gray, red]
assert repair([gray, gray, red], [accent] * 3) == [red] * 3
assert repair([gray, gray], [navy, navy]) == [fixed, fixed]
once = repair([gray, red, gray], [navy, accent, mono])
assert repair(once, [navy, accent, mono]) == once
print("Color checks passed")
