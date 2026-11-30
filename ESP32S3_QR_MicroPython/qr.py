# Small QR code encoder for MicroPython (also runs on normal Python).
# Byte mode, error correction level M, versions 1-10 (up to 213 bytes).
#
#   q = QR("https://wa.me/91XXXXXXXXXX")
#   q.size            -> modules per side (21, 25, ... 57)
#   q.get(x, y)       -> True for a dark module

# ECC level M: (ec codewords per block, [(block count, data codewords per block), ...])
_ECC_M = {
    1: (10, [(1, 16)]),
    2: (16, [(1, 28)]),
    3: (26, [(1, 44)]),
    4: (18, [(2, 32)]),
    5: (24, [(2, 43)]),
    6: (16, [(4, 27)]),
    7: (18, [(4, 31)]),
    8: (22, [(2, 38), (2, 39)]),
    9: (22, [(3, 36), (2, 37)]),
    10: (26, [(4, 43), (1, 44)]),
}
_ALIGN = {
    1: [], 2: [6, 18], 3: [6, 22], 4: [6, 26], 5: [6, 30], 6: [6, 34],
    7: [6, 22, 38], 8: [6, 24, 42], 9: [6, 26, 46], 10: [6, 28, 50],
}
_REMAINDER_BITS = {1: 0, 2: 7, 3: 7, 4: 7, 5: 7, 6: 7, 7: 0, 8: 0, 9: 0, 10: 0}
MAX_VERSION = 10

# GF(256) tables for Reed-Solomon
_EXP = bytearray(512)
_LOG = bytearray(256)
_v = 1
for _i in range(255):
    _EXP[_i] = _v
    _LOG[_v] = _i
    _v <<= 1
    if _v & 0x100:
        _v ^= 0x11D
for _i in range(255, 512):
    _EXP[_i] = _EXP[_i - 255]


def _gf_mul(a, b):
    if a == 0 or b == 0:
        return 0
    return _EXP[_LOG[a] + _LOG[b]]


def _rs_generator(degree):
    g = [1]
    for i in range(degree):
        ng = [0] * (len(g) + 1)
        for j in range(len(g)):
            ng[j] ^= g[j]
            ng[j + 1] ^= _gf_mul(g[j], _EXP[i])
        g = ng
    return g


def _rs_remainder(data, degree):
    gen = _rs_generator(degree)
    rem = [0] * degree
    for b in data:
        factor = b ^ rem[0]
        rem = rem[1:] + [0]
        if factor:
            for i in range(degree):
                rem[i] ^= _gf_mul(gen[i + 1], factor)
    return rem


def _data_capacity(version):
    ec, groups = _ECC_M[version]
    return sum(n * d for n, d in groups)


def _bch_format(mask):
    data = (0b00 << 3) | mask          # ECC level M = 00
    rem = data
    for _ in range(10):
        rem = (rem << 1) ^ ((rem >> 9) * 0x537)
    return ((data << 10) | rem) ^ 0x5412


def _bch_version(version):
    rem = version
    for _ in range(12):
        rem = (rem << 1) ^ ((rem >> 11) * 0x1F25)
    return (version << 12) | rem


class QR:
    def __init__(self, text, mask=None):
        if isinstance(text, str):
            data = text.encode("utf-8")
        else:
            data = bytes(text)

        self.version = 0
        for v in range(1, MAX_VERSION + 1):
            count_bits = 8 if v < 10 else 16
            if 4 + count_bits + 8 * len(data) <= 8 * _data_capacity(v):
                self.version = v
                break
        if not self.version:
            raise ValueError("text too long for a QR code on this screen (max ~200 characters)")

        v = self.version
        self.size = 17 + 4 * v
        codewords = self._make_codewords(data)

        n = self.size
        self._m = [bytearray(n) for _ in range(n)]       # module colour (1 = dark)
        self._f = [bytearray(n) for _ in range(n)]       # 1 = function pattern (not data)
        self._draw_function_patterns()
        self._draw_codewords(codewords)

        if mask is None:
            best, best_score = 0, None
            for m in range(8):
                self._apply_mask(m)
                self._draw_format(m)
                score = self._penalty()
                if best_score is None or score < best_score:
                    best, best_score = m, score
                self._apply_mask(m)                       # XOR again = undo
            mask = best
        self.mask = mask
        self._apply_mask(mask)
        self._draw_format(mask)
        self._f = None

    def get(self, x, y):
        return self._m[y][x] == 1

    # ---------- data ----------
    def _make_codewords(self, data):
        v = self.version
        bits = []

        def put(value, length):
            for i in range(length - 1, -1, -1):
                bits.append((value >> i) & 1)

        put(0b0100, 4)                                    # byte mode
        put(len(data), 8 if v < 10 else 16)
        for b in data:
            put(b, 8)
        cap = _data_capacity(v) * 8
        put(0, min(4, cap - len(bits)))                   # terminator
        while len(bits) % 8:
            bits.append(0)
        pad = (0xEC, 0x11)
        i = 0
        while len(bits) < cap:
            put(pad[i & 1], 8)
            i += 1

        words = []
        for i in range(0, len(bits), 8):
            w = 0
            for b in bits[i:i + 8]:
                w = (w << 1) | b
            words.append(w)

        ec_len, groups = _ECC_M[v]
        blocks, ecc_blocks = [], []
        pos = 0
        for count, dlen in groups:
            for _ in range(count):
                blk = words[pos:pos + dlen]
                pos += dlen
                blocks.append(blk)
                ecc_blocks.append(_rs_remainder(blk, ec_len))

        out = []
        longest = max(len(b) for b in blocks)
        for i in range(longest):                          # interleave data
            for b in blocks:
                if i < len(b):
                    out.append(b[i])
        for i in range(ec_len):                           # interleave ecc
            for b in ecc_blocks:
                out.append(b[i])
        return out

    # ---------- drawing ----------
    def _set(self, x, y, dark, function=True):
        self._m[y][x] = 1 if dark else 0
        if function:
            self._f[y][x] = 1

    def _draw_finder(self, cx, cy):
        n = self.size
        for dy in range(-4, 5):
            for dx in range(-4, 5):
                x, y = cx + dx, cy + dy
                if 0 <= x < n and 0 <= y < n:
                    d = max(abs(dx), abs(dy))
                    self._set(x, y, d != 2 and d != 4)

    def _draw_function_patterns(self):
        n = self.size
        for i in range(n):                                # timing
            self._set(6, i, i % 2 == 0)
            self._set(i, 6, i % 2 == 0)
        self._draw_finder(3, 3)
        self._draw_finder(n - 4, 3)
        self._draw_finder(3, n - 4)

        pos = _ALIGN[self.version]
        k = len(pos)
        for i in range(k):
            for j in range(k):
                if (i == 0 and j == 0) or (i == 0 and j == k - 1) or (i == k - 1 and j == 0):
                    continue
                cx, cy = pos[i], pos[j]
                for dy in range(-2, 3):
                    for dx in range(-2, 3):
                        self._set(cx + dx, cy + dy, max(abs(dx), abs(dy)) != 1)

        self._draw_format(0)                              # reserve format areas
        if self.version >= 7:
            bits = _bch_version(self.version)
            for i in range(18):
                dark = (bits >> i) & 1
                a, b = n - 11 + i % 3, i // 3
                self._set(a, b, dark)
                self._set(b, a, dark)

    def _draw_format(self, mask):
        n = self.size
        bits = _bch_format(mask)
        for i in range(6):
            self._set(8, i, (bits >> i) & 1)
        self._set(8, 7, (bits >> 6) & 1)
        self._set(8, 8, (bits >> 7) & 1)
        self._set(7, 8, (bits >> 8) & 1)
        for i in range(9, 15):
            self._set(14 - i, 8, (bits >> i) & 1)
        for i in range(8):
            self._set(n - 1 - i, 8, (bits >> i) & 1)
        for i in range(8, 15):
            self._set(8, n - 15 + i, (bits >> i) & 1)
        self._set(8, n - 8, True)                         # always-dark module

    def _draw_codewords(self, words):
        n = self.size
        total_bits = len(words) * 8 + _REMAINDER_BITS[self.version]
        i = 0
        right = n - 1
        while right >= 1:
            if right == 6:
                right = 5
            for vert in range(n):
                for j in range(2):
                    x = right - j
                    upward = ((right + 1) & 2) == 0
                    y = n - 1 - vert if upward else vert
                    if not self._f[y][x] and i < total_bits:
                        dark = 0
                        if i < len(words) * 8:
                            dark = (words[i >> 3] >> (7 - (i & 7))) & 1
                        self._m[y][x] = dark
                        i += 1
            right -= 2

    def _apply_mask(self, mask):
        n = self.size
        for y in range(n):
            row, frow = self._m[y], self._f[y]
            for x in range(n):
                if frow[x]:
                    continue
                if mask == 0:
                    inv = (x + y) % 2 == 0
                elif mask == 1:
                    inv = y % 2 == 0
                elif mask == 2:
                    inv = x % 3 == 0
                elif mask == 3:
                    inv = (x + y) % 3 == 0
                elif mask == 4:
                    inv = (x // 3 + y // 2) % 2 == 0
                elif mask == 5:
                    inv = x * y % 2 + x * y % 3 == 0
                elif mask == 6:
                    inv = (x * y % 2 + x * y % 3) % 2 == 0
                else:
                    inv = ((x + y) % 2 + x * y % 3) % 2 == 0
                if inv:
                    row[x] ^= 1

    def _penalty(self):
        n = self.size
        m = self._m
        score = 0
        dark = 0
        # rule 1 (runs of 5+) and rule 3 (finder-like 1011101 with 4 light) on rows and columns
        for horizontal in (True, False):
            for a in range(n):
                run_color, run_len = -1, 0
                line = bytearray(n)
                for b in range(n):
                    c = m[a][b] if horizontal else m[b][a]
                    line[b] = c
                    if c == run_color:
                        run_len += 1
                        if run_len == 5:
                            score += 3
                        elif run_len > 5:
                            score += 1
                    else:
                        run_color, run_len = c, 1
                for b in range(n - 6):
                    if (line[b] and not line[b + 1] and line[b + 2] and line[b + 3]
                            and line[b + 4] and not line[b + 5] and line[b + 6]):
                        before = b >= 4 and not (line[b - 1] or line[b - 2] or line[b - 3] or line[b - 4])
                        after = b + 10 < n and not (line[b + 7] or line[b + 8] or line[b + 9] or line[b + 10])
                        if before or after:
                            score += 40
        # rule 2 (2x2 blocks) and dark count
        for y in range(n):
            row = m[y]
            for x in range(n):
                dark += row[x]
                if x < n - 1 and y < n - 1:
                    c = row[x]
                    if c == row[x + 1] == m[y + 1][x] == m[y + 1][x + 1]:
                        score += 3
        # rule 4 (balance)
        total = n * n
        k = abs(dark * 20 - total * 10) // total
        score += k * 10
        return score
