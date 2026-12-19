"""End-to-end tests with real photos. They run only when ATTENDAI_TEST_FACES points at a folder containing
obama.jpg, obama2.jpg, obama3.jpg and biden.jpg (two different people, three photos of one of them).
No photos are shipped with the project."""
import base64
import os
from pathlib import Path

import cv2
import numpy as np
import pytest

FACES = os.getenv("ATTENDAI_TEST_FACES")
pytestmark = pytest.mark.skipif(not FACES or not (Path(FACES) / "obama.jpg").exists(),
                                reason="set ATTENDAI_TEST_FACES to a folder of sample photos")


def img(name):
    return cv2.imread(str(Path(FACES) / f"{name}.jpg"))


def url(bgr, q=88):
    ok, buf = cv2.imencode(".jpg", bgr, [cv2.IMWRITE_JPEG_QUALITY, q])
    return "data:image/jpeg;base64," + base64.b64encode(buf.tobytes()).decode()


def brighter(bgr, k=1.18):
    return np.clip(bgr.astype(np.float32) * k, 0, 255).astype(np.uint8)


def side_by_side(a, b, h=480):
    f = lambda x: cv2.resize(x, (int(x.shape[1] * h / x.shape[0]), h))  # noqa: E731
    return np.hstack([f(a), f(b)])


@pytest.fixture(scope="module")
def world(client, teacher):
    c = client.post("/api/classes", headers=teacher, json={"code": "FACES", "name": "Face tests"}).json()
    ids = {}
    for key, roll, name in (("A", "1", "Person A"), ("B", "2", "Person B"), ("C", "3", "Person C")):
        s = client.post(f"/api/classes/{c['id']}/students", headers=teacher,
                        json={"roll_no": roll, "name": name, "email": f"{key.lower()}@school.test"}).json()
        client.post(f"/api/students/{s['id']}/consent", headers=teacher, json={"agreed": True})
        ids[key] = s["id"]
    return {"class": c["id"], "ids": ids}


def enroll(client, teacher, sid, bgr):
    return client.post(f"/api/students/{sid}/enroll", headers=teacher, json={"image": url(bgr)}).json()


def test_01_enrolment_rules(client, teacher, world):
    A, B, C = (world["ids"][k] for k in "ABC")
    assert enroll(client, teacher, A, img("obama"))["accepted"]
    assert enroll(client, teacher, A, img("obama3"))["accepted"]
    assert enroll(client, teacher, A, brighter(img("obama"), 0.8))["accepted"] is not None
    dup = enroll(client, teacher, A, img("obama"))
    assert not dup["accepted"] and dup["reason"] == "duplicate"
    wrong = enroll(client, teacher, A, img("biden"))
    assert not wrong["accepted"] and wrong["reason"] == "different_person"
    assert enroll(client, teacher, B, img("biden"))["accepted"]
    assert enroll(client, teacher, B, cv2.flip(img("biden"), 1))["accepted"]
    twin = enroll(client, teacher, C, img("obama2"))                       # same face as A, enrolling under C
    assert not twin["accepted"] and twin["reason"] == "matches_other_student" and "Person A" in twin["message"]
    both = enroll(client, teacher, C, side_by_side(img("obama"), img("biden")))
    assert not both["accepted"] and both["reason"] == "multiple_faces"
    nothing = enroll(client, teacher, C, np.full((300, 300, 3), 128, np.uint8))
    assert not nothing["accepted"] and nothing["reason"] == "no_face"
    blurry = enroll(client, teacher, C, cv2.GaussianBlur(img("biden"), (0, 0), 14))
    assert not blurry["accepted"]


def test_02_classroom_recognition_marks_once(client, teacher, world):
    s = client.post("/api/sessions", headers=teacher, json={"class_id": world["class"], "title": "Faces live"}).json()
    world["sid"] = s["id"]
    r = client.post(f"/api/sessions/{s['id']}/recognize", headers=teacher, json={"image": url(img("obama2"))}).json()
    f = r["faces"][0]
    assert f["decision"] == "matched" and f["student"]["name"] == "Person A" and f["marked"] is True and f["distance"] < 0.5
    again = client.post(f"/api/sessions/{s['id']}/recognize", headers=teacher, json={"image": url(img("obama2"))}).json()
    assert again["faces"][0]["marked"] is False                            # never marked twice
    assert again["counts"]["present"] == 1


def test_03_two_people_in_one_frame(client, teacher, world):
    r = client.post(f"/api/sessions/{world['sid']}/recognize", headers=teacher,
                    json={"image": url(side_by_side(img("obama3"), img("biden")))}).json()
    names = sorted(f["student"]["name"] for f in r["faces"] if f["decision"] == "matched")
    assert names == ["Person A", "Person B"]
    assert r["counts"]["present"] == 2 and r["latency_ms"] < 4000


def test_04_unknown_face_and_bad_frames_never_marked(client, teacher, world):
    cls2 = client.post("/api/classes", headers=teacher, json={"code": "ONLYA", "name": "Only A"}).json()
    sa = client.post(f"/api/classes/{cls2['id']}/students", headers=teacher, json={"roll_no": "1", "name": "A2"}).json()
    client.post(f"/api/students/{sa['id']}/consent", headers=teacher, json={"agreed": True})
    assert enroll(client, teacher, sa["id"], img("obama"))["accepted"]
    s2 = client.post("/api/sessions", headers=teacher, json={"class_id": cls2["id"], "title": "Stranger"}).json()
    r = client.post(f"/api/sessions/{s2['id']}/recognize", headers=teacher, json={"image": url(img("biden"))}).json()
    assert r["faces"][0]["decision"] == "unknown" and "marked" not in r["faces"][0]
    assert r["counts"]["present"] == 0
    r = client.post(f"/api/sessions/{s2['id']}/recognize", headers=teacher,
                    json={"image": url(cv2.GaussianBlur(img("obama2"), (0, 0), 14))}).json()
    assert all(f["decision"] != "matched" for f in r["faces"]) and r["counts"]["present"] == 0
    r = client.post(f"/api/sessions/{s2['id']}/recognize", headers=teacher, json={"image": url(np.zeros((240, 320, 3), np.uint8))}).json()
    assert r["faces"] == []


def test_05_secure_mode_liveness(client, teacher, world, monkeypatch):
    from app.services import face_engine as fe
    s = client.post("/api/sessions", headers=teacher, json={"class_id": world["class"], "title": "Secure", "mode": "secure"}).json()
    # in secure mode plain recognition identifies but does not mark
    r = client.post(f"/api/sessions/{s['id']}/recognize", headers=teacher, json={"image": url(img("obama2"))}).json()
    assert r["faces"][0]["decision"] == "matched" and "marked" not in r["faces"][0] and r["counts"]["present"] == 0
    base = fe.analyze(fe.decode_image(url(img("obama2"))))[0]
    frame = url(img("obama2"))

    def run(yaws):
        ch = client.post(f"/api/sessions/{s['id']}/secure/challenge", headers=teacher).json()
        sign = {"left": 1, "right": -1}
        first, second = ch["steps"]
        series = [0.0, 0.1 * sign[first], 0.22 * sign[first], 0.04 * sign[first], 0.0, 0.1 * sign[second], 0.22 * sign[second], 0.0]
        queue = [fe.Face(**{**base.__dict__, "yaw": y}) for y in (series if yaws is None else yaws)]
        monkeypatch.setattr(fe, "analyze", lambda *a, **k: [queue.pop(0)])
        return client.post(f"/api/sessions/{s['id']}/secure/verify", headers=teacher, json={"token": ch["token"], "frames": [frame] * len(queue)}).json()

    flat = run([0.0] * 8)                                      # a still photo: never turns
    assert flat["passed"] is False
    ok = run(None)
    assert ok["passed"] and ok["matched"] and ok["student"]["name"] == "Person A" and ok["status"] in ("present", "late")
    rec = client.get(f"/api/sessions/{s['id']}", headers=teacher).json()
    mine = [x for x in rec["roster"] if x["name"] == "Person A"][0]
    assert mine["liveness"] is True and mine["method"] == "face"


def test_06_calibration_from_real_embeddings(client, teacher, world):
    r = client.get(f"/api/ml/calibration?class_id={world['class']}", headers=teacher).json()
    assert r["ready"] and r["genuine_pairs"] >= 2 and r["impostor_pairs"] >= 2
    assert r["genuine_mean"] < 0.5 < r["impostor_mean"]
    assert 0.3 <= r["suggested_threshold"] <= 0.8
    assert sum(r["genuine_hist"]) == r["genuine_pairs"]


def test_07_playground_is_stateless(client):
    emb = client.post("/api/playground/embed", json={"images": [url(img("obama")), url(img("obama3"))]}).json()["results"]
    assert all(e["ok"] and len(e["embedding"]) == 128 for e in emb)
    enrolled = [e["embedding"] for e in emb]
    same = client.post("/api/playground/verify", json={"enrolled": enrolled, "image": url(img("obama2"))}).json()["faces"][0]
    diff = client.post("/api/playground/verify", json={"enrolled": enrolled, "image": url(img("biden"))}).json()["faces"][0]
    assert same["decision"] == "match" and diff["decision"] == "no_match" and same["distance"] < diff["distance"]


def test_08_erasure_removes_recognition(client, teacher, world):
    A = world["ids"]["A"]
    assert client.delete(f"/api/students/{A}/templates", headers=teacher).status_code == 204
    import time
    from app.services import gallery
    gallery.invalidate()
    s = client.post("/api/sessions", headers=teacher, json={"class_id": world["class"], "title": "After erase"}).json()
    r = client.post(f"/api/sessions/{s['id']}/recognize", headers=teacher, json={"image": url(img("obama2"))}).json()
    assert r["faces"][0]["decision"] != "matched"
    assert client.delete(f"/api/students/{world['ids']['B']}", headers=teacher).status_code == 204


# ------------------------------------------------------------------ report with face photos
def test_20_photo_report_excel_and_email(client, teacher, world):
    import io
    from datetime import timedelta
    from openpyxl import load_workbook
    from app.database import SessionLocal
    from app.models import Attendance, utcnow
    from app.services import report

    c2 = client.post("/api/classes", headers=teacher, json={"code": "PHOTO", "name": "Photo class"}).json()
    st = client.post(f"/api/classes/{c2['id']}/students", headers=teacher, json={"roll_no": "1", "name": "Person A"}).json()
    client.post(f"/api/students/{st['id']}/consent", headers=teacher, json={"agreed": True})
    assert enroll(client, teacher, st["id"], img("obama"))["accepted"]
    s = client.post("/api/sessions", headers=teacher, json={"class_id": c2["id"], "title": "With photos",
                                                              "capture_photos": True}).json()
    assert s["capture_photos"] is True
    r = client.post(f"/api/sessions/{s['id']}/recognize", headers=teacher, json={"image": url(img("obama2"))}).json()
    assert r["faces"][0]["marked"] is True
    # stored encrypted: no JPEG header in the database value
    with SessionLocal() as db:
        rec = db.query(Attendance).filter_by(session_id=s["id"]).one()
        assert rec.snapshot_enc and "/9j/" not in rec.snapshot_enc
    x = client.get(f"/api/sessions/{s['id']}/report.xlsx", headers=teacher)
    assert x.status_code == 200 and x.headers["content-type"].startswith("application/vnd.openxmlformats")
    ws = load_workbook(io.BytesIO(x.content))["Attendance"]
    assert len(ws._images) == 1                                        # one face photo embedded
    assert any(row[2].value == "Person A" and row[4].value == "present" for row in ws.iter_rows(min_row=5))
    # closing sends the report email with the Excel attached
    client.post(f"/api/sessions/{s['id']}/close", headers=teacher)
    box = client.get("/api/email/outbox", headers=teacher).json()["items"]
    rep = next(m for m in box if m["kind"] == "report" and "With photos" in m["subject"])
    assert ".xlsx" in rep["body"] and "inline face photos" in rep["body"]
    # snapshots are deleted after the retention window
    with SessionLocal() as db:
        db.query(Attendance).filter_by(session_id=s["id"]).update({Attendance.marked_at: utcnow() - timedelta(hours=999)})
        db.commit()
        assert report.purge_snapshots(db) >= 1
        assert db.query(Attendance).filter_by(session_id=s["id"], snapshot_enc=None).count() >= 1


def test_21_erase_face_removes_snapshots(client, teacher, world):
    from app.database import SessionLocal
    from app.models import Attendance
    c3 = client.post("/api/classes", headers=teacher, json={"code": "ERASE", "name": "Erase class"}).json()
    st = client.post(f"/api/classes/{c3['id']}/students", headers=teacher, json={"roll_no": "1", "name": "Person B"}).json()
    client.post(f"/api/students/{st['id']}/consent", headers=teacher, json={"agreed": True})
    assert enroll(client, teacher, st["id"], img("biden"))["accepted"]
    s = client.post("/api/sessions", headers=teacher, json={"class_id": c3["id"], "title": "Erase", "capture_photos": True}).json()
    assert client.post(f"/api/sessions/{s['id']}/recognize", headers=teacher, json={"image": url(img("biden"))}).json()["faces"][0]["marked"]
    with SessionLocal() as db:
        assert db.query(Attendance).filter(Attendance.student_id == st["id"], Attendance.snapshot_enc.isnot(None)).count() == 1
    client.delete(f"/api/students/{st['id']}/templates", headers=teacher)
    with SessionLocal() as db:
        assert db.query(Attendance).filter(Attendance.student_id == st["id"], Attendance.snapshot_enc.isnot(None)).count() == 0


def test_30_playground_identify_and_report(client):
    import io
    from openpyxl import load_workbook
    people = []
    for name, shots in (("Alice", ["obama", "obama3"]), ("Bob", ["biden"])):
        embs = []
        for sname in shots:
            r = client.post("/api/playground/embed", json={"images": [url(img(sname))]}).json()["results"][0]
            assert r["ok"]
            embs.append(r["embedding"])
        people.append({"name": name, "embeddings": embs})
    r = client.post("/api/playground/identify", json={"people": people, "image": url(img("obama2"))}).json()
    f = r["faces"][0]
    assert f["decision"] == "matched" and f["person"] == "Alice" and f["thumb"].startswith("data:image/jpeg")
    two = client.post("/api/playground/identify", json={"people": people, "image": url(side_by_side(img("obama2"), img("biden")))}).json()
    assert sorted(x["person"] for x in two["faces"]) == ["Alice", "Bob"]
    only_bob = client.post("/api/playground/identify", json={"people": people[1:], "image": url(img("obama2"))}).json()
    assert only_bob["faces"][0]["decision"] in ("unknown", "ambiguous") and "person" not in only_bob["faces"][0]
    rep = client.post("/api/playground/report", json={"title": "T", "rows": [
        {"name": "Alice", "status": "present", "time": "10:00:00", "photo": f["thumb"]}, {"name": "Bob", "status": "absent"}]})
    assert rep.status_code == 200
    ws = load_workbook(io.BytesIO(rep.content))["Attendance"]
    assert len(ws._images) == 1
