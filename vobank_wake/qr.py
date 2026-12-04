"""A tiny QR code encoder for the terminal (byte mode, error correction L, versions 1-6, stdlib only).

autopilot-remote draws its pairing QR in a browser page with a vendored JavaScript library and has no Python
encoder, so this module is written from the QR specification (ISO/IEC 18004) for the relay's pairing link, which
is at most ~134 bytes. Versions 7+ (which need version-information blocks) are not supported on purpose.
"""

import sys
from typing import List

# version -> (error-correction codewords per block, [(block count, data codewords per block)]) for level L
_BLOCKS = {
    1: (7, [(1, 19)]), 2: (10, [(1, 34)]), 3: (15, [(1, 55)]),
    4: (20, [(1, 80)]), 5: (26, [(1, 108)]), 6: (18, [(2, 68)]),
}
_ALIGN = {1: [], 2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30], 6: [6, 34]}

_EXP = [0] * 512
_LOG = [0] * 256
_x = 1
for _i in range(255):
    _EXP[_i] = _x
    _LOG[_x] = _i
    _x <<= 1
    if _x & 0x100:
        _x ^= 0x11D
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]


def _gmul(a: int, b: int) -> int:
    return 0 if a == 0 or b == 0 else _EXP[_LOG[a] + _LOG[b]]


def rs_generator(degree: int) -> List[int]:
    """Coefficients (highest power first, leading 1 included) of the Reed-Solomon generator polynomial."""
    g = [1]
    for i in range(degree):
        nxt = [0] * (len(g) + 1)
        for j, c in enumerate(g):
            nxt[j] ^= c
            nxt[j + 1] ^= _gmul(c, _EXP[i])
        g = nxt
    return g


def rs_remainder(data: List[int], degree: int) -> List[int]:
    """The `degree` error-correction codewords for `data`."""
    gen = rs_generator(degree)
    rem = [0] * degree
    for byte in data:
        factor = byte ^ rem[0]
        rem = rem[1:] + [0]
        for i in range(degree):
            rem[i] ^= _gmul(gen[i + 1], factor)
    return rem


def format_bits(mask: int) -> int:
    """The 15 format-information bits for error-correction level L and `mask` (BCH(15,5), XOR 0x5412)."""
    data = (0b01 << 3) | mask
    rem = data
    for _ in range(10):
        rem = (rem << 1) ^ ((rem >> 9) * 0x537)
    return ((data << 10) | rem) ^ 0x5412


def _codewords(payload: bytes, version: int) -> List[int]:
    ec_len, groups = _BLOCKS[version]
    total = sum(n * d for n, d in groups)
    bits = "0100" + format(len(payload), "08b") + "".join(format(b, "08b") for b in payload)
    if len(bits) > total * 8:
        raise ValueError("data too long for this QR version")
    bits += "0" * min(4, total * 8 - len(bits))
    bits += "0" * (-len(bits) % 8)
    data = [int(bits[i:i + 8], 2) for i in range(0, len(bits), 8)]
    pad = 0
    while len(data) < total:
        data.append((0xEC, 0x11)[pad % 2])
        pad += 1
    blocks, pos = [], 0
    for n, d in groups:
        for _ in range(n):
            blocks.append(data[pos:pos + d])
            pos += d
    ecs = [rs_remainder(b, ec_len) for b in blocks]
    out: List[int] = []
    for i in range(max(len(b) for b in blocks)):
        out += [b[i] for b in blocks if i < len(b)]
    for i in range(ec_len):
        out += [e[i] for e in ecs]
    return out


def _mask_hit(mask: int, x: int, y: int) -> bool:
    return [(x + y) % 2 == 0, y % 2 == 0, x % 3 == 0, (x + y) % 3 == 0, (x // 3 + y // 2) % 2 == 0,
            x * y % 2 + x * y % 3 == 0, (x * y % 2 + x * y % 3) % 2 == 0,
            ((x + y) % 2 + x * y % 3) % 2 == 0][mask]


def _penalty(m: List[List[bool]]) -> int:
    n = len(m)
    score = 0
    lines = [[m[y][x] for x in range(n)] for y in range(n)] + [[m[y][x] for y in range(n)] for x in range(n)]
    for line in lines:
        run = 1
        for i in range(1, n + 1):
            if i < n and line[i] == line[i - 1]:
                run += 1
            else:
                if run >= 5:
                    score += 3 + run - 5
                run = 1
        s = "".join("1" if v else "0" for v in line)
        for pat in ("10111010000", "00001011101"):
            start = s.find(pat)
            while start != -1:
                score += 40
                start = s.find(pat, start + 1)
    for y in range(n - 1):
        for x in range(n - 1):
            if m[y][x] == m[y][x + 1] == m[y + 1][x] == m[y + 1][x + 1]:
                score += 3
    dark = sum(v for row in m for v in row)
    score += 10 * max(0, (abs(dark * 20 - n * n * 10) + n * n - 1) // (n * n) - 1)
    return score


def encode(text: str) -> List[List[bool]]:
    """The module matrix (True = dark) of a QR code holding `text` as UTF-8. Raises ValueError if too long."""
    payload = text.encode("utf-8")
    version = next((v for v in sorted(_BLOCKS) if len(payload) + 2 <= sum(n * d for n, d in _BLOCKS[v][1])), None)
    if version is None:
        raise ValueError("text too long for the built-in QR encoder")
    size = 17 + 4 * version
    cw = _codewords(payload, version)
    mod = [[False] * size for _ in range(size)]
    fn = [[False] * size for _ in range(size)]

    def setf(x: int, y: int, dark: bool) -> None:
        if 0 <= x < size and 0 <= y < size:
            mod[y][x] = dark
            fn[y][x] = True

    for i in range(size):
        setf(6, i, i % 2 == 0)
        setf(i, 6, i % 2 == 0)
    for cx, cy in ((3, 3), (size - 4, 3), (3, size - 4)):
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                setf(cx + dx, cy + dy, max(abs(dx), abs(dy)) not in (2, 4))
    pos = _ALIGN[version]
    for i, ax in enumerate(pos):
        for j, ay in enumerate(pos):
            if (i == 0 and j == 0) or (i == 0 and j == len(pos) - 1) or (i == len(pos) - 1 and j == 0):
                continue
            for dy in range(-2, 3):
                for dx in range(-2, 3):
                    setf(ax + dx, ay + dy, max(abs(dx), abs(dy)) != 1)

    def draw_format(mask: int) -> None:
        bits = format_bits(mask)
        b = lambda i: (bits >> i) & 1 == 1  # noqa: E731
        for i in range(6):
            setf(8, i, b(i))
        setf(8, 7, b(6))
        setf(8, 8, b(7))
        setf(7, 8, b(8))
        for i in range(9, 15):
            setf(14 - i, 8, b(i))
        for i in range(8):
            setf(size - 1 - i, 8, b(i))
        for i in range(8, 15):
            setf(8, size - 15 + i, b(i))
        setf(8, size - 8, True)

    draw_format(0)   # reserve the format areas before placing data
    i = 0
    right = size - 1
    while right >= 1:
        if right == 6:
            right = 5
        for vert in range(size):
            for j in range(2):
                x = right - j
                y = size - 1 - vert if ((right + 1) & 2) == 0 else vert
                if not fn[y][x] and i < len(cw) * 8:
                    mod[y][x] = (cw[i >> 3] >> (7 - (i & 7))) & 1 == 1
                    i += 1
        right -= 2
    best, best_score = None, None
    for mask in range(8):
        cand = [[mod[y][x] ^ (not fn[y][x] and _mask_hit(mask, x, y)) for x in range(size)] for y in range(size)]
        # format bits depend on the mask: draw them on the candidate
        saved = (mod, fn)
        mod = cand
        draw_format(mask)
        score = _penalty(cand)
        mod, fn = saved
        if best_score is None or score < best_score:
            best, best_score = cand, score
    return best  # type: ignore[return-value]


def render(matrix: List[List[bool]], border: int = 4, color: bool = True) -> str:
    """Text for a terminal. With `color` (ANSI, half-block characters) the code is black on white whatever the
    terminal theme; without, plain '##' and spaces (wider but works anywhere)."""
    n = len(matrix)
    size = n + 2 * border
    grid = [[False] * size for _ in range(size)]
    for y in range(n):
        for x in range(n):
            grid[y + border][x + border] = matrix[y][x]
    lines = []
    if color:
        for y in range(0, size, 2):
            row = ""
            for x in range(size):
                top = grid[y][x]
                bot = grid[y + 1][x] if y + 1 < size else False
                row += f"\x1b[{30 if top else 97};{40 if bot else 107}m▀"
            lines.append(row + "\x1b[0m")
    else:
        for row in grid:
            lines.append("".join("  " if not v else "##" for v in row).replace("  ", "  "))
    return "\n".join(lines)


def print_qr(text: str, stream=None) -> None:
    """Print `text` as a QR code to `stream` (default stdout); falls back to plain characters if the stream cannot
    show half blocks."""
    out = stream or sys.stdout
    m = encode(text)
    enc = getattr(out, "encoding", None) or "ascii"
    try:
        "▀".encode(enc)
        color = True
    except (UnicodeEncodeError, LookupError):
        color = False
    print(render(m, color=color), file=out)
