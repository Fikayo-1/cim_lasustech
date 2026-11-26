"""Checks for webpush.py against published test vectors, and (when Node.js is installed) against Node's own crypto,
which decrypts the push body and verifies the VAPID signature the way a browser's push service would."""
import json
import os
import shutil
import subprocess
import tempfile

import webpush as wp


def test_vectors():
    # FIPS-197 appendix C.1
    rk = wp._expand(bytes(range(16)))
    assert wp._encrypt_block(rk, bytes.fromhex("00112233445566778899aabbccddeeff")).hex() == "69c4e0d86a7b0430d8cdb78070b4c55a"
    # GCM spec (McGrew & Viega) test cases 1, 2 and 3
    assert wp.aes128gcm_encrypt(bytes(16), bytes(12), b"").hex() == "58e2fccefa7e3061367f1d57a4e7455a"
    assert wp.aes128gcm_encrypt(bytes(16), bytes(12), bytes(16)).hex() == "0388dace60b6a392f328c2b971b2fe78" + "ab6e47d42cec13bdf53a67b21257bddf"
    key = bytes.fromhex("feffe9928665731c6d6a8f9467308308")
    iv = bytes.fromhex("cafebabefacedbaddecaf888")
    pt = bytes.fromhex("d9313225f88406e5a55909c5aff5269a86a7a9531534f7da2e4c303d8a318a721c3c0c95956809532fcf0e2449a6b525b16aedf5aa0de657ba637b391aafd255")
    ct = wp.aes128gcm_encrypt(key, iv, pt)
    assert ct[:-16].hex().startswith("42831ec2217774244b7221b784d0d49ce3aa212f2c02a4e035c17e2329aca12e")
    assert ct[-16:].hex() == "4d5c2af327cd64a62cf35abd2ba6fab4"
    # The curve: the generator has order N; ECDH agrees both ways; signatures verify, tampered ones don't.
    assert wp.mul(wp.N, wp.G) is None and wp.on_curve(wp.G)
    a, b = wp.new_private_key(), wp.new_private_key()
    assert wp.mul(a, wp.mul(b)) == wp.mul(b, wp.mul(a))
    sig = wp.sign(a, b"hello")
    assert wp.verify(wp.mul(a), b"hello", sig) and not wp.verify(wp.mul(a), b"hellO", sig)
    print("ok: test vectors")


NODE_CHECK = r"""
const crypto = require("crypto");
const t = JSON.parse(require("fs").readFileSync(process.argv[2], "utf8"));
const b = (s) => Buffer.from(s, "base64url");
// 1. Decrypt the body as the browser would (RFC 8291).
const ua = crypto.createECDH("prime256v1"); ua.setPrivateKey(b(t.ua_private));
const body = Buffer.from(t.body, "hex");
const salt = body.subarray(0, 16), idlen = body[20], asPub = body.subarray(21, 21 + idlen), ct = body.subarray(21 + idlen);
const shared = ua.computeSecret(asPub);
const hmac = (k, d) => crypto.createHmac("sha256", k).update(d).digest();
const ikm = hmac(hmac(b(t.auth), shared), Buffer.concat([Buffer.from("WebPush: info\0"), ua.getPublicKey(), asPub, Buffer.from([1])]));
const prk = hmac(salt, ikm);
const cek = hmac(prk, Buffer.from("Content-Encoding: aes128gcm\0\x01")).subarray(0, 16);
const nonce = hmac(prk, Buffer.from("Content-Encoding: nonce\0\x01")).subarray(0, 12);
const d = crypto.createDecipheriv("aes-128-gcm", cek, nonce);
d.setAuthTag(ct.subarray(ct.length - 16));
const plain = Buffer.concat([d.update(ct.subarray(0, ct.length - 16)), d.final()]);
if (plain[plain.length - 1] !== 2) throw new Error("bad padding delimiter");
// 2. Verify the VAPID JWT with the public key (ES256, r||s).
const [h, c, s] = t.jwt.split(".");
const pub = crypto.createPublicKey({ key: { kty: "EC", crv: "P-256", x: b(t.vapid_public).subarray(1, 33).toString("base64url"),
  y: b(t.vapid_public).subarray(33).toString("base64url") }, format: "jwk" });
const ok = crypto.verify("sha256", Buffer.from(h + "." + c), { key: pub, dsaEncoding: "ieee-p1363" }, b(s));
console.log(JSON.stringify({ text: plain.subarray(0, plain.length - 1).toString(), jwt_ok: ok, claims: JSON.parse(b(c).toString()) }));
"""


def test_against_node():
    node = shutil.which("node")
    if not node:
        print("skipped: Node.js not installed")
        return
    ua_private = wp.new_private_key()
    auth = os.urandom(16)
    payload = {"title": "Live now", "body": "Prayer night ✨ is live", "url": "/app#programs"}
    body = wp.encrypt(json.dumps(payload).encode(), wp.b64u(wp.encode_point(wp.mul(ua_private))), wp.b64u(auth))
    tmp = tempfile.mkdtemp()
    vapid = wp.Vapid(os.path.join(tmp, "vapid.key"), "mailto:test@example.com")
    jwt = vapid.authorization("https://fcm.googleapis.com/fcm/send/abc").split("t=")[1].split(",")[0]
    with open(os.path.join(tmp, "t.json"), "w") as f:
        json.dump({"ua_private": wp.b64u(ua_private.to_bytes(32, "big")), "auth": wp.b64u(auth), "body": body.hex(),
                   "jwt": jwt, "vapid_public": vapid.public_b64}, f)
    with open(os.path.join(tmp, "check.js"), "w") as f:
        f.write(NODE_CHECK)
    out = json.loads(subprocess.check_output([node, os.path.join(tmp, "check.js"), os.path.join(tmp, "t.json")], text=True))
    assert json.loads(out["text"]) == payload, out
    assert out["jwt_ok"] and out["claims"]["aud"] == "https://fcm.googleapis.com", out
    print("ok: Node decrypts the push and verifies the VAPID signature")


if __name__ == "__main__":
    test_vectors()
    test_against_node()
