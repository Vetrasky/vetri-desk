"""E-posta gönderimi (SMTP). SMTP_HOST ve SMTP_FROM tanımlı değilse özellik kapalıdır."""
import os
import smtplib
import ssl
from email.message import EmailMessage


def enabled():
    return bool(os.getenv("SMTP_HOST") and os.getenv("SMTP_FROM"))


def send(to, subject, body):
    msg = EmailMessage()  # başlıklarda satır sonu varsa ValueError verir (başlık enjeksiyonu engeli)
    msg["From"], msg["To"], msg["Subject"] = os.environ["SMTP_FROM"], to, subject
    msg.set_content(body)
    host, port, ctx = os.environ["SMTP_HOST"], int(os.getenv("SMTP_PORT", "587")), ssl.create_default_context()
    smtp = smtplib.SMTP_SSL(host, port, timeout=15, context=ctx) if port == 465 else smtplib.SMTP(host, port, timeout=15)
    with smtp:
        if port != 465 and os.getenv("SMTP_STARTTLS", "1") != "0":
            smtp.starttls(context=ctx)  # TLS yoksa gönderme: şifresiz yola düşülmez
        if os.getenv("SMTP_USER"):
            smtp.login(os.environ["SMTP_USER"], os.getenv("SMTP_PASS", ""))
        smtp.send_message(msg)
