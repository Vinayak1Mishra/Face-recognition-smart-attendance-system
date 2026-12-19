"""API behaviour that needs no face photos."""


def test_health_and_ml_status_are_public(client):
    h = client.get("/api/health").json()
    assert h["status"] == "ok" and h["database"] == "SQLite"
    m = client.get("/api/ml/status").json()
    assert m["engine"]["embedder"]["dimensions"] == 128
    assert m["privacy"]["stores_photos"] is False


def test_login_rules(client):
    assert client.post("/api/auth/login", json={"email": "teacher@attendai.demo", "password": "nope"}).status_code == 401
    assert client.get("/api/classes").status_code == 401
    assert client.get("/api/classes", headers={"Authorization": "Bearer garbage"}).status_code == 401


def test_register_and_isolation(client, teacher):
    r = client.post("/api/auth/register", json={"name": "Other Teacher", "email": "other@school.test", "password": "Passw0rd!x"})
    assert r.status_code == 201
    other = {"Authorization": "Bearer " + r.json()["token"]}
    assert client.get("/api/classes", headers=other).json() == []          # sees none of the demo classes
    cid = client.get("/api/classes", headers=teacher).json()[0]["id"]
    assert client.get(f"/api/classes/{cid}/students", headers=other).status_code == 404
    assert client.post("/api/auth/register", json={"name": "X Y", "email": "other@school.test", "password": "Passw0rd!x"}).status_code == 409


def test_class_student_crud_and_consent_gate(client, teacher):
    c = client.post("/api/classes", headers=teacher, json={"code": "T-1", "name": "Test class"}).json()
    s = client.post(f"/api/classes/{c['id']}/students", headers=teacher,
                    json={"roll_no": "1", "name": "Test Student", "email": "t@school.test"}).json()
    assert client.post(f"/api/classes/{c['id']}/students", headers=teacher,
                       json={"roll_no": "1", "name": "Dup"}).status_code == 409
    assert client.post(f"/api/classes/{c['id']}/students", headers=teacher,
                       json={"roll_no": "2", "name": "Bad Email", "email": "nope"}).status_code == 422
    # no consent -> no enrolment
    r = client.post(f"/api/students/{s['id']}/enroll", headers=teacher, json={"image": "data:image/jpeg;base64,AAAA" + "A" * 40})
    assert r.status_code == 409 and "consent" in r.json()["detail"].lower()
    assert client.post(f"/api/students/{s['id']}/consent", headers=teacher, json={"agreed": False}).status_code == 400
    ok = client.post(f"/api/students/{s['id']}/consent", headers=teacher, json={"agreed": True}).json()
    assert ok["consent_at"]
    # garbage image is a clean 400, not a crash
    r = client.post(f"/api/students/{s['id']}/enroll", headers=teacher, json={"image": "data:image/jpeg;base64,AAAA" + "A" * 40})
    assert r.status_code == 400
    # threshold bounds
    assert client.patch(f"/api/classes/{c['id']}", headers=teacher, json={"threshold": 0.1}).status_code == 422
    assert client.patch(f"/api/classes/{c['id']}", headers=teacher, json={"threshold": 0.45}).json()["threshold"] == 0.45
    assert client.delete(f"/api/students/{s['id']}", headers=teacher).status_code == 204
    assert client.delete(f"/api/classes/{c['id']}", headers=teacher).status_code == 204


def test_session_lifecycle_manual_close_emails_reports(client, teacher):
    cid = client.get("/api/classes", headers=teacher).json()[1]["id"]     # IoT lab
    s = client.post("/api/sessions", headers=teacher, json={"class_id": cid, "title": "Pytest lecture"}).json()
    studs = client.get(f"/api/classes/{cid}/students", headers=teacher).json()
    assert client.patch(f"/api/sessions/{s['id']}/attendance/{studs[0]['id']}", headers=teacher, json={"status": "present"}).json()["ok"]
    assert client.patch(f"/api/sessions/{s['id']}/attendance/{studs[1]['id']}", headers=teacher, json={"status": "excused"}).json()["ok"]
    assert client.patch(f"/api/sessions/{s['id']}/attendance/{studs[2]['id']}", headers=teacher, json={"status": "flying"}).status_code == 422
    done = client.post(f"/api/sessions/{s['id']}/close", headers=teacher).json()
    n = len(studs)
    assert done["status"] == "closed" and done["counts"]["present"] == 1 and done["counts"]["excused"] == 1
    assert done["counts"]["absent"] == n - 2
    # closed sessions refuse new frames
    r = client.post(f"/api/sessions/{s['id']}/recognize", headers=teacher, json={"image": "data:image/jpeg;base64," + "A" * 40})
    assert r.status_code == 409
    box = client.get("/api/email/outbox", headers=teacher).json()
    kinds = {i["kind"] for i in box["items"]}
    assert "report" in kinds and box["provider"] == "outbox"
    summary = [i for i in box["items"] if i["kind"] == "report"][0]
    assert summary["status"] == "skipped"            # demo address: logged, never sent
    # reports
    m = client.get(f"/api/reports/class/{cid}", headers=teacher).json()
    assert len(m["rows"]) == n and m["trend"][-1]["title"] == "Pytest lecture"
    csv = client.get(f"/api/reports/class/{cid}/export.csv", headers=teacher)
    assert csv.status_code == 200 and csv.text.splitlines()[0].startswith("Roll no,Name")
    assert "attachment" in csv.headers["content-disposition"]
    o = client.get("/api/reports/overview", headers=teacher).json()
    assert o["kpis"]["students"] >= 34 and o["trend"]


def test_calibration_not_ready_without_faces(client, teacher):
    r = client.get("/api/ml/calibration", headers=teacher).json()
    assert r["ready"] is False and r["templates"] == 0


def test_secure_challenge_and_bad_token(client, teacher):
    cid = client.get("/api/classes", headers=teacher).json()[0]["id"]
    s = client.post("/api/sessions", headers=teacher, json={"class_id": cid, "title": "Secure", "mode": "secure"}).json()
    ch = client.post(f"/api/sessions/{s['id']}/secure/challenge", headers=teacher).json()
    assert sorted(ch["steps"]) == ["left", "right"]
    frame = "data:image/jpeg;base64," + "A" * 40
    r = client.post(f"/api/sessions/{s['id']}/secure/verify", headers=teacher, json={"token": "bad", "frames": [frame] * 4})
    assert r.status_code == 400
    # a token minted for another session is refused
    s2 = client.post("/api/sessions", headers=teacher, json={"class_id": cid, "title": "Secure 2", "mode": "secure"}).json()
    r = client.post(f"/api/sessions/{s2['id']}/secure/verify", headers=teacher, json={"token": ch["token"], "frames": [frame] * 4})
    assert r.status_code == 400


def test_playground_validation(client):
    assert client.post("/api/playground/verify", json={"enrolled": [[0.1] * 5], "image": "x" * 30}).status_code == 400
    assert client.post("/api/playground/embed", json={"images": ["not-an-image-at-all"]}).status_code == 400


def test_report_xlsx_and_email_without_photos(client, teacher):
    import io
    from openpyxl import load_workbook
    cid = client.get("/api/classes", headers=teacher).json()[0]["id"]
    s = client.post("/api/sessions", headers=teacher, json={"class_id": cid, "title": "Report test"}).json()
    assert s["capture_photos"] is False
    x = client.get(f"/api/sessions/{s['id']}/report.xlsx", headers=teacher)
    assert x.status_code == 200
    wb = load_workbook(io.BytesIO(x.content))
    assert wb.sheetnames == ["Attendance", "Summary"]
    r = client.post(f"/api/sessions/{s['id']}/report/email", headers=teacher).json()
    assert r["status"] in ("skipped", "logged", "sent")
    assert client.get(f"/api/sessions/{s['id']}/report.xlsx").status_code == 401
