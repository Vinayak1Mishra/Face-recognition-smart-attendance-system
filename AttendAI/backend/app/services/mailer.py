"""Email: Resend (HTTPS) > Gmail SMTP (app password) > outbox only.

Every message is saved in the email_outbox table whatever happens, so the UI can show
exactly what was (or would have been) sent. With no keys configured the app still works:
messages are logged as "logged" and nothing leaves the server.
"""
import base64
import json
import smtplib
import ssl
import urllib.request
from email.message import EmailMessage

from sqlalchemy.orm import Session

from .. import config
from ..models import EmailOutbox


def provider() -> str:
    if config.RESEND_API_KEY:
        return "resend"
    if config.GMAIL_USER and config.GMAIL_APP_PASSWORD:
        return "gmail"
    return "outbox"


def _send_resend(to, subject, body, html, inline, attachments):
    payload = {"from": config.EMAIL_FROM, "to": [to], "subject": subject, "text": body}
    if html:
        payload["html"] = html
    files = [{"filename": n, "content": base64.b64encode(b).decode(), "content_id": cid} for cid, (n, b) in
             ((cid, (f"{cid}.jpg", b)) for cid, b in (inline or {}).items())]
    files += [{"filename": n, "content": base64.b64encode(b).decode()} for n, b, _ in (attachments or [])]
    if files:
        payload["attachments"] = files
    req = urllib.request.Request(
        "https://api.resend.com/emails", data=json.dumps(payload).encode(),
        headers={"Authorization": f"Bearer {config.RESEND_API_KEY}", "Content-Type": "application/json"}, method="POST")
    with urllib.request.urlopen(req, timeout=20) as r:
        if r.status >= 300:
            raise RuntimeError(f"Resend answered {r.status}")


def build_message(sender: str, to: str, subject: str, body: str, html=None, inline=None, attachments=None) -> EmailMessage:
    """Plain text + optional HTML with inline (cid:) images + optional file attachments."""
    msg = EmailMessage()
    msg["From"], msg["To"], msg["Subject"] = sender, to, subject
    msg.set_content(body)
    if html:
        msg.add_alternative(html, subtype="html")
        html_part = msg.get_payload()[1]
        for cid, data in (inline or {}).items():
            html_part.add_related(data, maintype="image", subtype="jpeg", cid=f"<{cid}>")
    for name, data, mime in attachments or []:
        maintype, subtype = mime.split("/", 1)
        msg.add_attachment(data, maintype=maintype, subtype=subtype, filename=name)
    return msg


def _send_gmail(to, subject, body, html, inline, attachments):
    msg = build_message(f"AttendAI <{config.GMAIL_USER}>", to, subject, body, html, inline, attachments)
    with smtplib.SMTP_SSL("smtp.gmail.com", 465, timeout=20, context=ssl.create_default_context()) as s:
        s.login(config.GMAIL_USER, config.GMAIL_APP_PASSWORD)
        s.send_message(msg)


def send(db: Session, to: str, subject: str, body: str, kind: str = "notice", html: str | None = None,
         inline: dict | None = None, attachments: list | None = None) -> EmailOutbox:
    prov = provider()
    note = ""
    if attachments or inline:
        note = "\n\n[Attachments: " + ", ".join([n for n, _, _ in (attachments or [])] +
                                                  ([f"{len(inline)} inline face photos"] if inline else [])) + "]"
    row = EmailOutbox(to_email=to, subject=subject[:250], body=body + note, kind=kind, provider=prov, status="logged")
    if to.lower().endswith(config.DEMO_EMAIL_SUFFIXES):
        row.status, row.error = "skipped", "Demo address, not sent."
    elif prov != "outbox":
        try:
            (_send_resend if prov == "resend" else _send_gmail)(to, subject, body, html, inline, attachments)
            row.status = "sent"
        except Exception as exc:  # noqa: BLE001  (network, auth, quota: record it, never crash attendance)
            row.status, row.error = "failed", str(exc)[:290]
    db.add(row)
    db.commit()
    return row


def present_notice(student_name: str, class_name: str, session_title: str, status: str, when: str) -> tuple[str, str]:
    subject = f"Attendance: you were marked {status} - {class_name}"
    body = (f"Hi {student_name},\n\nYou were marked {status.upper()} for \"{session_title}\" ({class_name}) at {when} UTC "
            f"by face recognition.\n\nIf this is wrong, tell your teacher and they will correct it.\n\n- AttendAI")
    return subject, body


def absent_notice(student_name: str, class_name: str, session_title: str) -> tuple[str, str]:
    return (f"Attendance: you were marked absent - {class_name}",
            f"Hi {student_name},\n\nYou were marked ABSENT for \"{session_title}\" ({class_name}).\n"
            f"If you attended, contact your teacher so the record can be corrected.\n\n- AttendAI")


def summary(teacher_name: str, class_name: str, title: str, present: int, late: int, absent: int,
            total: int, absentees: list[str]) -> tuple[str, str]:
    rate = round(100 * (present + late) / total) if total else 0
    lines = "\n".join(f"  - {n}" for n in absentees[:40]) or "  (none)"
    body = (f"Hi {teacher_name},\n\nSession closed: {title} ({class_name})\n\n"
            f"Present: {present}\nLate: {late}\nAbsent: {absent}\nAttendance: {rate}%\n\nAbsent students:\n{lines}\n\n- AttendAI")
    return f"Session summary: {title} - {rate}% attended", body
