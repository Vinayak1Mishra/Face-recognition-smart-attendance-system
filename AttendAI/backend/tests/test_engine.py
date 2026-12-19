"""Matching rules and the head-turn check, on synthetic vectors (no photos needed)."""
import numpy as np

from app.services import face_engine as fe


def vec(seed, scale=1.0):
    r = np.random.default_rng(seed)
    v = r.normal(size=128).astype(np.float32)
    return v / np.linalg.norm(v) * scale


def test_match_one_decisions():
    a, b = vec(1, 0.9), vec(2, 0.9)
    gallery = np.vstack([a, a + 0.01, b, b + 0.01]).astype(np.float32)
    owners = [1, 1, 2, 2]
    assert fe.match_one(a + 0.02, gallery, owners).student_id == 1
    assert fe.match_one(b + 0.02, gallery, owners).student_id == 2
    stranger = fe.match_one(vec(99, 0.9), gallery, owners)
    assert stranger.decision == "unknown" and stranger.student_id is None
    assert fe.match_one(a, np.zeros((0, 128), np.float32), []).decision == "unknown"


def test_ambiguous_when_two_people_are_equally_close():
    base = vec(5, 0.9)
    gallery = np.vstack([base + 0.015, base - 0.015]).astype(np.float32)
    m = fe.match_one(base, gallery, [1, 2])
    assert m.decision == "ambiguous" and m.student_id is None


def test_threshold_is_respected():
    a = vec(3, 0.9)
    q = a + 0.06
    gallery = a[None, :]
    d = float(np.linalg.norm(q - a))
    assert fe.match_one(q, gallery, [1], threshold=d + 0.05).decision == "matched"
    assert fe.match_one(q, gallery, [1], threshold=d - 0.01).decision == "unknown"


def mk(yaw, emb):
    return fe.Face(box=(0, 0, 1, 1), px=150, landmarks=[], yaw=yaw, roll_deg=0, sharpness=100, brightness=120,
                   score=1.0, embedding=emb)


def series(yaws, emb=None, other_at=None):
    e = emb if emb is not None else vec(7, 0.9)
    out = []
    for i, y in enumerate(yaws):
        out.append(mk(y, vec(8, 0.9) if other_at == i else e + np.random.default_rng(i).normal(0, 0.002, 128).astype(np.float32)))
    return out


def test_liveness_pass_and_order():
    ok = series([0.0, 0.1, 0.22, 0.05, 0.0, -0.08, -0.2, -0.05])
    assert fe.check_liveness(ok, ["left", "right"])["passed"]
    assert not fe.check_liveness(ok, ["right", "left"])["passed"]          # wrong order is rejected


def test_liveness_fails_without_turn_or_centre_or_with_swap():
    still = series([0.01, 0.02, 0.0, -0.01, 0.0, 0.02])
    assert "left" in fe.check_liveness(still, ["left", "right"])["reason"]
    no_centre = series([0.2, 0.22, 0.25, -0.2, -0.22, -0.25])              # jumps from one side to the other
    assert not fe.check_liveness(no_centre, ["left", "right"])["passed"]
    swapped = series([0.0, 0.2, 0.05, 0.0, -0.2, -0.05], other_at=4)       # a different face appears mid-check
    r = fe.check_liveness(swapped, ["left", "right"])
    assert not r["passed"] and "Different" in r["reason"]
    assert not fe.check_liveness(still[:3], ["left", "right"])["passed"]    # too few frames


def test_encrypted_templates_roundtrip():
    from app.security import decrypt_vector, encrypt_vector
    v = vec(11)
    tok = encrypt_vector(v)
    import base64
    assert np.allclose(decrypt_vector(tok), v) and len(tok) > 100
    assert base64.b64encode(v.astype("<f4").tobytes()).decode()[:24] not in tok   # not stored in the clear
    assert decrypt_vector("garbage") is None


def test_email_message_has_inline_photos_and_attachment():
    from app.services import mailer
    jpg = b"\xff\xd8\xff\xe0fakejpeg"
    msg = mailer.build_message("a@b.test", "t@c.test", "S", "plain", '<img src="cid:face0">', {"face0": jpg},
                               [("a.xlsx", b"PK", "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet")])
    kinds = [p.get_content_type() for p in msg.walk()]
    assert "text/html" in kinds and "image/jpeg" in kinds and any("spreadsheetml" in k for k in kinds)
    assert msg["To"] == "t@c.test"
