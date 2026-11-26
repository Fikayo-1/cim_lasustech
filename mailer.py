"""Outgoing email. Every message is kept in the outbox; it is also sent by SMTP when CIM_SMTP_HOST is set."""
import os
import smtplib
from email.message import EmailMessage

from markupsafe import escape

import db


def send(con, to, subject, html):
    if str(to).endswith("@no-login.cim.invalid"):   # added by a leader by hand: no inbox to write to
        return 0
    host = os.environ.get("CIM_SMTP_HOST")
    delivered, error = 0, ""
    if host:
        try:
            msg = EmailMessage()
            msg["From"] = os.environ.get("CIM_SMTP_FROM", "CIM Lasustech <no-reply@cimlasustech.org>")
            msg["To"] = to
            msg["Subject"] = subject
            msg.set_content("Open this email in an app that shows HTML to read it.")
            msg.add_alternative(html, subtype="html")
            with smtplib.SMTP(host, int(os.environ.get("CIM_SMTP_PORT", "587")), timeout=15) as s:
                s.starttls()
                if os.environ.get("CIM_SMTP_USER"):
                    s.login(os.environ["CIM_SMTP_USER"], os.environ.get("CIM_SMTP_PASSWORD", ""))
                s.send_message(msg)
            delivered = 1
        except Exception as e:   # the outbox still has it, so a leader can resend by hand
            error = str(e)[:300]
    con.execute("INSERT INTO outbox(to_email,subject,html,delivered,error,created_at) VALUES(?,?,?,?,?,?)",
                (to, subject, html, delivered, error, db.now()))
    return delivered


def paragraphs(text):
    """Editable plain text to email HTML: a blank line starts a paragraph, a new line is a line break."""
    parts = [p.strip() for p in str(text).split("\n\n") if p.strip()]
    return "".join("<p>" + str(escape(p)).replace("\n", "<br>") + "</p>" for p in parts)


def layout(title, body, button_text=None, button_url=None):
    btn = (f'<p style="margin:28px 0"><a href="{button_url}" style="background:#7a1630;color:#fff;padding:14px 26px;'
           f'border-radius:999px;text-decoration:none;font-weight:700;display:inline-block">{button_text}</a></p>') if button_url else ""
    return f"""<div style="background:#f6f1ec;padding:32px 12px;font-family:Arial,Helvetica,sans-serif">
<div style="max-width:560px;margin:0 auto;background:#fff;border-radius:18px;overflow:hidden;border:1px solid #eadfd6">
<div style="background:#4a0d1f;color:#fff;padding:22px 28px"><b style="letter-spacing:.14em;font-size:12px;color:#e9c46a">CIM LASUSTECH</b>
<div style="font-size:22px;font-weight:700;margin-top:6px">{title}</div></div>
<div style="padding:26px 28px;color:#2b1d1f;line-height:1.6;font-size:15px">{body}{btn}
<p style="color:#8a7a76;font-size:12px;margin-top:30px">Campus Invasion Movement · A viral discipleship-making movement · LASUSTECH</p></div></div></div>"""
