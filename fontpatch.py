"""Add Persian/Arabic glyphs to a Mi Band 3 font (.ft), keeping the English UI untouched.

Usage: python fontpatch.py official.ft patched.ft [preview.txt]

File layout (found by reading the official Mili_wuhan.ft; see README):
  0..11   header "HMZK..." (copied as is)
  12      u32 = size of section 1 (= 2 + 6*ranges + 61*glyphs)
  16      section 1: u16 range count, ranges of (first, last, index) u16 each,
          then 61-byte glyphs: 20 rows x 3 bytes (MSB = left pixel) + 1 advance byte
  after   section 2: same idea with 40-byte glyphs (20 rows x 2 bytes, no advance byte)
Section 1 has no Arabic glyphs; section 2 has them, drawn in a 10 px cell with the
joining strokes touching both edges. We copy those into section 1 unchanged (Arabic
ends up one row higher than Latin, as it does in section 2; some letters use all 20 rows,
so shifting them down is not possible).
"""
import struct
import sys

G1, G2, ROWS = 61, 40, 20
# Arabic script (letters, Persian digits), presentation forms A and B
WANT = [(0x0600, 0x06FF), (0xFB50, 0xFDFF), (0xFE70, 0xFEFF)]


def tables(d, pos):
    n = struct.unpack_from("<H", d, pos)[0]
    rs = [struct.unpack_from("<HHH", d, pos + 2 + 6 * i) for i in range(n)]
    return rs, pos + 2 + 6 * n


def glyph_map(d, pos, size):
    rs, base = tables(d, pos)
    return rs, base, {a + k: base + (i + k) * size for a, b, i in rs for k in range(b - a + 1)}


def patch(d):
    rs1, base1, m1 = glyph_map(d, 16, G1)
    sec1_len = 2 + 6 * len(rs1) + G1 * sum(b - a + 1 for a, b, _ in rs1)
    assert struct.unpack_from("<I", d, 12)[0] == sec1_len, "section 1 size field mismatch"
    sec2 = 16 + sec1_len
    rs2, base2, m2 = glyph_map(d, sec2, G2)
    assert sec2 + 2 + 6 * len(rs2) + G2 * sum(b - a + 1 for a, b, _ in rs2) == len(d)
    # each glyph is a 20-row bitmap: take the original ones as they are
    new = {}
    for cp, off in m2.items():
        if any(a <= cp <= b for a, b in WANT) and cp not in m1:
            rec = d[off:off + G2]
            rows = [rec[2 * r:2 * r + 2] + b"\0" for r in range(ROWS)]
            new[cp] = b"".join(rows) + bytes([10])
    # rebuild the section-1 range list: old ranges stay, new ones go in by code point
    news = []
    run = None
    for cp in sorted(new):
        if run and cp == run[1] + 1:
            run[1] = cp
        else:
            run = [cp, cp]
            news.append(run)
    allr = sorted([(a, b, "old", i) for a, b, i in rs1] + [(a, b, "new", 0) for a, b in news])
    out_r, out_g, idx = [], [], 0
    for a, b, kind, i in allr:
        out_r.append(struct.pack("<HHH", a, b, idx))
        for cp in range(a, b + 1):
            out_g.append(d[m1[cp]:m1[cp] + G1] if kind == "old" else new[cp])
        idx += b - a + 1
    for x, y in zip(allr, allr[1:]):
        assert x[1] < y[0], "ranges overlap"
    body = struct.pack("<H", len(out_r)) + b"".join(out_r) + b"".join(out_g)
    return d[:12] + struct.pack("<I", len(body)) + body + d[sec2:], new


def preview(d, text):
    rs, base, m = glyph_map(d, 16, G1)
    lines = [""] * ROWS
    for ch in text:
        off = m.get(ord(ch))
        for r in range(ROWS):
            v = int.from_bytes(d[off + 3 * r:off + 3 * r + 3], "big") if off is not None else 0
            lines[r] += "".join("#" if v >> (23 - k) & 1 else "." for k in range(10))
    return "\n".join(lines)


if __name__ == "__main__":
    src, dst = sys.argv[1:3]
    d = open(src, "rb").read()
    # round trip: with nothing to add the writer must reproduce the file byte for byte
    WANT_SAVE, WANT[:] = list(WANT), []
    assert patch(d)[0] == d, "round trip changed the file"
    WANT[:] = WANT_SAVE
    out, new = patch(d)
    open(dst, "wb").write(out)
    print(f"added {len(new)} glyphs; {len(d)} -> {len(out)} bytes")
    # the new file must still parse, and the old glyphs must be unchanged
    assert patch(out)[0] == out, "patched file is not stable"
    print("ok")
