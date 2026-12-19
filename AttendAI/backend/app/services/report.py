"""Attendance report: an Excel sheet (with face photos when the session captured them) and an HTML email."""
import html as _html
import io
from datetime import timedelta

from openpyxl import Workbook
from openpyxl.drawing.image import Image as XlImage
from openpyxl.styles import Alignment, Font, PatternFill
from sqlalchemy.orm import Session

from .. import config
from ..models import Attendance, AttendanceSession, Student, User, utcnow
from ..security import decrypt_blob
from . import attendance as att
from . import mailer

XLSX_MIME = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
_FILL = {"present": "C6F0DC", "late": "FBE7A6", "absent": "F7C1CB", "excused": "C3DBF5"}


def purge_snapshots(db: Session) -> int:
    """Delete face snapshots older than SNAPSHOT_TTL_HOURS. Cheap, so it runs on session reads."""
    cutoff = utcnow() - timedelta(hours=config.SNAPSHOT_TTL_HOURS)
    n = (db.query(Attendance).filter(Attendance.snapshot_enc.isnot(None), Attendance.marked_at < cutoff)
         .update({Attendance.snapshot_enc: None}, synchronize_session=False))
    if n:
        db.commit()
    return n


def collect(db: Session, sess: AttendanceSession) -> list[dict]:
    recs = {r.student_id: r for r in db.query(Attendance).filter_by(session_id=sess.id).all()}
    rows = []
    for st in db.query(Student).filter_by(class_id=sess.class_id).order_by(Student.roll_no).all():
        r = recs.get(st.id)
        snap = decrypt_blob(r.snapshot_enc) if r and r.snapshot_enc else None
        rows.append({"roll_no": st.roll_no, "name": st.name, "email": st.email or "",
                     "status": r.status if r else ("absent" if sess.status == "closed" else "waiting"),
                     "time": r.marked_at.strftime("%H:%M:%S") if r else "", "method": r.method if r else "",
                     "distance": round(r.distance, 3) if r and r.distance is not None else None,
                     "live": bool(r.liveness) if r else False, "photo": snap or None})
    return rows


def build_xlsx(sess: AttendanceSession, rows: list[dict]) -> bytes:
    wb = Workbook()
    ws = wb.active
    ws.title = "Attendance"
    cls = sess.classroom
    ws["A1"] = f"{sess.title} | {cls.name} ({cls.code})"
    ws["A1"].font = Font(bold=True, size=14)
    ws["A2"] = f"Started {sess.started_at:%Y-%m-%d %H:%M} UTC | mode: {sess.mode} | photos: {'yes' if sess.capture_photos else 'no'}"
    head = ["Photo", "Roll no", "Name", "Email", "Status", "Time (UTC)", "Method", "Distance", "Live check"]
    for i, h in enumerate(head, 1):
        c = ws.cell(row=4, column=i, value=h)
        c.font, c.fill = Font(bold=True, color="FFFFFF"), PatternFill("solid", fgColor="1F2A5A")
    for n, w in enumerate([14, 11, 26, 30, 11, 12, 10, 10, 11], 1):
        ws.column_dimensions[chr(64 + n)].width = w
    for i, r in enumerate(rows, 5):
        vals = ["", r["roll_no"], r["name"], r["email"], r["status"], r["time"], r["method"], r["distance"],
                "yes" if r["live"] else ""]
        for j, v in enumerate(vals, 1):
            ws.cell(row=i, column=j, value=v)
        ws.cell(row=i, column=5).fill = PatternFill("solid", fgColor=_FILL.get(r["status"], "FFFFFF"))
        if r["photo"]:
            img = XlImage(io.BytesIO(r["photo"]))
            img.width = img.height = 72
            ws.add_image(img, f"A{i}")
            ws.row_dimensions[i].height = 56
        for j in range(1, 10):
            ws.cell(row=i, column=j).alignment = Alignment(vertical="center")
    ws.freeze_panes = "A5"
    s2 = wb.create_sheet("Summary")
    c = att.counts_from_rows(rows)
    for i, (k, v) in enumerate([("Total students", c["total"]), ("Present", c["present"]), ("Late", c["late"]),
                                ("Absent", c["absent"]), ("Excused", c["excused"]), ("Attendance %", c["rate"])], 1):
        s2.cell(row=i, column=1, value=k).font = Font(bold=True)
        s2.cell(row=i, column=2, value=v)
    s2.column_dimensions["A"].width = 18
    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()


def _html_table(rows: list[dict], inline: dict) -> str:
    e = _html.escape
    out = ['<table style="border-collapse:collapse;font:14px Arial,sans-serif" cellpadding="6">',
           '<tr style="background:#1f2a5a;color:#fff"><th>Photo</th><th>Roll</th><th>Name</th><th>Status</th><th>Time</th></tr>']
    for i, r in enumerate(rows):
        img = ""
        if r["photo"]:
            cid = f"face{i}"
            inline[cid] = r["photo"]
            img = f'<img src="cid:{cid}" width="56" height="56" style="border-radius:8px" alt="{e(r["name"])}">'
        bg = _FILL.get(r["status"], "#ffffff")
        out.append(f'<tr style="border-bottom:1px solid #ddd"><td>{img}</td><td>{e(r["roll_no"])}</td><td>{e(r["name"])}</td>'
                   f'<td style="background:#{bg}">{e(r["status"])}</td><td>{e(r["time"])}</td></tr>')
    out.append("</table>")
    return "".join(out)


def send_report(db: Session, sess: AttendanceSession, to: str, who: str, kind: str = "report"):
    rows = collect(db, sess)
    c = att.counts_from_rows(rows)
    cls = sess.classroom
    subject = f"Attendance report: {sess.title} ({cls.code}) - {c['rate']}% attended"
    photos = sum(1 for r in rows if r["photo"])
    absent = [f"{r['roll_no']} {r['name']}" for r in rows if r["status"] == "absent"]
    body = (f"Hi {who},\n\nAttendance report for \"{sess.title}\" ({cls.name}).\n\n"
            f"Present {c['present']}, late {c['late']}, absent {c['absent']} of {c['total']} ({c['rate']}%).\n"
            f"Face photos included: {photos}. The full list is in the attached Excel file.\n\n"
            "Absent:\n" + ("\n".join(f"  - {a}" for a in absent[:50]) or "  (none)") + "\n\n- AttendAI")
    inline: dict = {}
    table = _html_table([r for r in rows if r["status"] in ("present", "late", "excused") or r["photo"]], inline)
    html = (f'<div style="font:14px Arial,sans-serif"><p>Hi {_html.escape(who)},</p><p>Attendance report for '
            f'<b>{_html.escape(sess.title)}</b> ({_html.escape(cls.name)}): <b>{c["present"]} present, {c["late"]} late, '
            f'{c["absent"]} absent</b> of {c["total"]} ({c["rate"]}%). The full list is attached as Excel.</p>{table}'
            f'<p style="color:#666">Absent: {_html.escape(", ".join(absent[:50]) or "none")}</p>'
            f'<p style="color:#888;font-size:12px">Face photos are small snapshots kept encrypted for {config.SNAPSHOT_TTL_HOURS} hours, '
            f'then deleted. Sent by AttendAI.</p></div>')
    fname = "attendance-" + "".join(ch if ch.isalnum() else "-" for ch in f"{cls.code}-{sess.started_at:%Y%m%d-%H%M}") + ".xlsx"
    return mailer.send(db, to, subject, body, kind=kind, html=html, inline=inline,
                       attachments=[(fname, build_xlsx(sess, rows), XLSX_MIME)])


def report_recipient(user: User) -> str:
    return config.REPORT_TO or user.email
