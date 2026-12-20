"""Keccak-256 function selector for the marketplace read API."""
MASK = 2**64 - 1
ROT = [0, 1, 62, 28, 27, 36, 44, 6, 55, 20, 3, 10, 43, 25, 39, 41, 45, 15, 21, 8, 18, 2, 61, 56, 14]
RC = [0x1, 0x8082, 0x800000000000808A, 0x8000000080008000, 0x808B, 0x80000001,
      0x8000000080008081, 0x8000000000008009, 0x8A, 0x88, 0x80008009, 0x8000000A,
      0x8000808B, 0x800000000000008B, 0x8000000000008089, 0x8000000000008003,
      0x8000000000008002, 0x8000000000000080, 0x800A, 0x800000008000000A,
      0x8000000080008081, 0x8000000000008080, 0x80000001, 0x8000000080008008]


def rotate(value, bits):
    return ((value << bits) | (value >> (64 - bits))) & MASK


def selector(signature):
    payload = bytearray(signature.encode("ascii"))
    if len(payload) >= 135:
        raise ValueError("Function signature is too long.")
    payload += b"\x01" + bytes(135 - len(payload))
    payload[-1] |= 128
    state = [int.from_bytes(payload[i:i + 8], "little") for i in range(0, 136, 8)] + [0] * 8
    for constant in RC:
        parity = [state[x] ^ state[x + 5] ^ state[x + 10] ^ state[x + 15] ^ state[x + 20] for x in range(5)]
        spread = [parity[(x - 1) % 5] ^ rotate(parity[(x + 1) % 5], 1) for x in range(5)]
        mixed = [0] * 25
        for i, value in enumerate(state):
            x, y = i % 5, i // 5
            mixed[y + 5 * ((2 * x + 3 * y) % 5)] = rotate(value ^ spread[x], ROT[i])
        for i in range(25):
            row, x = i - i % 5, i % 5
            state[i] = mixed[i] ^ (~mixed[row + (x + 1) % 5] & mixed[row + (x + 2) % 5])
        state[0] ^= constant
    return state[0].to_bytes(8, "little")[:4].hex()
