"""Web Push with no third-party packages: VAPID (RFC 8292) and aes128gcm payload encryption (RFC 8291 / RFC 8188).

Pure Python on purpose: cheap shared hosting can't always build the usual `cryptography` package. It's fast
enough for a campus movement (a few milliseconds per message). The P-256 arithmetic isn't constant-time; it signs
with the server's VAPID key, which is acceptable here, but don't reuse this for anything more sensitive."""
import base64
import hashlib
import hmac
import json
import os
import secrets
import struct
import time
import urllib.error
import urllib.request
from urllib.parse import urlparse

# ---------------------------------------------------------------- P-256
P = 0xFFFFFFFF00000001000000000000000000000000FFFFFFFFFFFFFFFFFFFFFFFF
A = P - 3
B = 0x5AC635D8AA3A93E7B3EBBD55769886BC651D06B0CC53B0F63BCE3C3E27D2604B
N = 0xFFFFFFFF00000000FFFFFFFFFFFFFFFFBCE6FAADA7179E84F3B9CAC2FC632551
G = (0x6B17D1F2E12C4247F8BCE6E563A440F277037D812DEB33A0F4A13945D898C296,
     0x4FE342E2FE1A7F9B8EE7EB4A7C0F9E162BCE33576B315ECECBB6406837BF51F5)


def _add(p, q):
    if p is None:
        return q
    if q is None:
        return p
    if p[0] == q[0]:
        if (p[1] + q[1]) % P == 0:
            return None
        lam = (3 * p[0] * p[0] + A) * pow(2 * p[1], -1, P) % P
    else:
        lam = (q[1] - p[1]) * pow(q[0] - p[0], -1, P) % P
    x = (lam * lam - p[0] - q[0]) % P
    return x, (lam * (p[0] - x) - p[1]) % P


def _jacobian_mul(k, pt):
    """k·pt using Jacobian coordinates (one inversion at the end)."""
    def dbl(X, Y, Z):
        if not Y:
            return 0, 0, 0
        YY = Y * Y % P
        S = 4 * X * YY % P
        ZZ = Z * Z % P
        M = 3 * (X - ZZ) * (X + ZZ) % P
        X3 = (M * M - 2 * S) % P
        return X3, (M * (S - X3) - 8 * YY * YY) % P, 2 * Y * Z % P

    def add(X1, Y1, Z1, x2, y2):   # Jacobian + affine
        if not Z1:
            return x2, y2, 1
        Z1Z1 = Z1 * Z1 % P
        U2 = x2 * Z1Z1 % P
        S2 = y2 * Z1 * Z1Z1 % P
        H = (U2 - X1) % P
        r = (S2 - Y1) % P
        if not H:
            return dbl(X1, Y1, Z1) if not r else (0, 0, 0)
        HH = H * H % P
        HHH = H * HH % P
        V = X1 * HH % P
        X3 = (r * r - HHH - 2 * V) % P
        return X3, (r * (V - X3) - Y1 * HHH) % P, Z1 * H % P

    X, Y, Z = 0, 0, 0
    for bit in bin(k)[2:]:
        X, Y, Z = dbl(X, Y, Z)
        if bit == "1":
            X, Y, Z = add(X, Y, Z, pt[0], pt[1])
    if not Z:
        return None
    zi = pow(Z, -1, P)
    return X * zi * zi % P, Y * zi * zi * zi % P


def mul(k, pt=G):
    return _jacobian_mul(k % N, pt)


def on_curve(pt):
    return pt is not None and (pt[1] * pt[1] - pt[0] ** 3 - A * pt[0] - B) % P == 0


def encode_point(pt):
    return b"\x04" + pt[0].to_bytes(32, "big") + pt[1].to_bytes(32, "big")


def decode_point(raw):
    if len(raw) != 65 or raw[0] != 4:
        raise ValueError("not an uncompressed P-256 point")
    pt = (int.from_bytes(raw[1:33], "big"), int.from_bytes(raw[33:], "big"))
    if not on_curve(pt):
        raise ValueError("point not on P-256")
    return pt


def new_private_key():
    return secrets.randbelow(N - 1) + 1


def sign(priv, message):
    """ECDSA P-256 / SHA-256, as the 64-byte r‖s that JWTs (ES256) use."""
    z = int.from_bytes(hashlib.sha256(message).digest(), "big")
    while True:
        k = new_private_key()
        r = mul(k)[0] % N
        s = pow(k, -1, N) * (z + r * priv) % N
        if r and s:
            return r.to_bytes(32, "big") + s.to_bytes(32, "big")


def verify(pub, message, sig):
    r, s = int.from_bytes(sig[:32], "big"), int.from_bytes(sig[32:], "big")
    if not (0 < r < N and 0 < s < N):
        return False
    z = int.from_bytes(hashlib.sha256(message).digest(), "big")
    w = pow(s, -1, N)
    pt = _add(mul(z * w), mul(r * w, pub))
    return pt is not None and pt[0] % N == r


# ---------------------------------------------------------------- AES-128-GCM
SBOX = bytes.fromhex(
    "637c777bf26b6fc53001672bfed7ab76ca82c97dfa5947f0add4a2af9ca472c0b7fd9326363ff7cc34a5e5f171d8311504c723c31896059a071280e2eb27b275"
    "09832c1a1b6e5aa0523bd6b329e32f8453d100ed20fcb15b6acbbe394a4c58cfd0efaafb434d338545f9027f503c9fa851a3408f929d38f5bcb6da2110fff3d2"
    "cd0c13ec5f974417c4a77e3d645d197360814fdc222a908846eeb814de5e0bdbe0323a0a4906245cc2d3ac629195e479e7c8376d8dd54ea96c56f4ea657aae08"
    "ba78252e1ca6b4c6e8dd741f4bbd8b8a703eb5664803f60e613557b986c11d9ee1f8981169d98e949b1e87e9ce5528df8ca1890dbfe6426841992d0fb054bb16")


def _xtime(b):
    return ((b << 1) ^ 0x1B) & 0xFF if b & 0x80 else b << 1


def _expand(key):
    w = [list(key[i:i + 4]) for i in range(0, 16, 4)]
    rcon = 1
    for i in range(4, 44):
        t = list(w[i - 1])
        if i % 4 == 0:
            t = [SBOX[b] for b in t[1:] + t[:1]]
            t[0] ^= rcon
            rcon = _xtime(rcon)
        w.append([a ^ b for a, b in zip(w[i - 4], t)])
    return [sum(w[r * 4:r * 4 + 4], []) for r in range(11)]


def _encrypt_block(rk, block):
    s = [a ^ b for a, b in zip(block, rk[0])]
    for rnd in range(1, 11):
        s = [SBOX[b] for b in s]
        s = [s[(c * 4 + r + 4 * r) % 16] for c in range(4) for r in range(4)]   # ShiftRows (column-major state)
        if rnd != 10:
            out = []
            for c in range(4):
                a = s[c * 4:c * 4 + 4]
                t = a[0] ^ a[1] ^ a[2] ^ a[3]
                out += [a[i] ^ t ^ _xtime(a[i] ^ a[(i + 1) % 4]) for i in range(4)]
            s = out
        s = [a ^ b for a, b in zip(s, rk[rnd])]
    return bytes(s)


def _gmul(x, y):
    R = 0xE1 << 120
    z = 0
    for i in range(127, -1, -1):
        if (y >> i) & 1:
            z ^= x
        x = (x >> 1) ^ R if x & 1 else x >> 1
    return z


def aes128gcm_encrypt(key, nonce, plaintext, aad=b""):
    rk = _expand(key)
    H = int.from_bytes(_encrypt_block(rk, bytes(16)), "big")
    j0 = nonce + b"\x00\x00\x00\x01"
    out = bytearray()
    counter = 2
    for i in range(0, len(plaintext), 16):
        ks = _encrypt_block(rk, nonce + counter.to_bytes(4, "big"))
        out += bytes(a ^ b for a, b in zip(plaintext[i:i + 16], ks))
        counter += 1
    ghash = 0
    for data in (aad, bytes(out)):
        for i in range(0, len(data), 16):
            ghash = _gmul(ghash ^ int.from_bytes(data[i:i + 16].ljust(16, b"\x00"), "big"), H)
    ghash = _gmul(ghash ^ ((len(aad) * 8) << 64 | len(out) * 8), H)
    tag = bytes(a ^ b for a, b in zip(_encrypt_block(rk, j0), ghash.to_bytes(16, "big")))
    return bytes(out) + tag


# ---------------------------------------------------------------- Web Push
def b64u(data):
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode()


def unb64u(s):
    return base64.urlsafe_b64decode(s + "=" * (-len(s) % 4))


def _hmac(key, data):
    return hmac.new(key, data, hashlib.sha256).digest()


def encrypt(payload, p256dh, auth, as_private=None, salt=None):
    """The aes128gcm body for one subscription (RFC 8291). as_private and salt are only passed in tests."""
    ua_public = unb64u(p256dh)
    auth_secret = unb64u(auth)
    as_private = as_private or new_private_key()
    as_public = encode_point(mul(as_private))
    shared = mul(as_private, decode_point(ua_public))[0].to_bytes(32, "big")
    prk_key = _hmac(auth_secret, shared)
    ikm = _hmac(prk_key, b"WebPush: info\x00" + ua_public + as_public + b"\x01")
    salt = salt or secrets.token_bytes(16)
    prk = _hmac(salt, ikm)
    cek = _hmac(prk, b"Content-Encoding: aes128gcm\x00\x01")[:16]
    nonce = _hmac(prk, b"Content-Encoding: nonce\x00\x01")[:12]
    header = salt + struct.pack(">I", 4096) + bytes([len(as_public)]) + as_public
    return header + aes128gcm_encrypt(cek, nonce, payload + b"\x02")


class Vapid:
    """The server's push identity: a P-256 key pair kept in a file next to the database."""

    def __init__(self, path, subject):
        self.subject = subject
        if os.path.exists(path):
            self.private = int(open(path).read().strip(), 16)
        else:
            self.private = new_private_key()
            with open(path, "w") as f:
                f.write(format(self.private, "x"))
        self.public = mul(self.private)
        self.public_b64 = b64u(encode_point(self.public))

    def authorization(self, endpoint):
        u = urlparse(endpoint)
        header = b64u(json.dumps({"typ": "JWT", "alg": "ES256"}, separators=(",", ":")).encode())
        claims = b64u(json.dumps({"aud": f"{u.scheme}://{u.netloc}", "exp": int(time.time()) + 12 * 3600,
                                  "sub": self.subject}, separators=(",", ":")).encode())
        signing_input = f"{header}.{claims}".encode()
        return f"vapid t={header}.{claims}.{b64u(sign(self.private, signing_input))}, k={self.public_b64}"


def send(vapid, sub, data, ttl=24 * 3600, timeout=10):
    """Send one message. Returns the HTTP status; 404 and 410 mean the subscription is gone and should be deleted."""
    body = encrypt(json.dumps(data).encode(), sub["p256dh"], sub["auth"])
    req = urllib.request.Request(sub["endpoint"], data=body, method="POST", headers={
        "Authorization": vapid.authorization(sub["endpoint"]), "Content-Encoding": "aes128gcm",
        "Content-Type": "application/octet-stream", "TTL": str(ttl), "Urgency": "normal"})
    try:
        with urllib.request.urlopen(req, timeout=timeout) as r:
            return r.status
    except urllib.error.HTTPError as e:
        return e.code
