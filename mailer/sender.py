"""
Send cold emails via Gmail SMTP with resume PDF attachment.
"""
import smtplib
from email.mime.multipart import MIMEMultipart
from email.mime.text import MIMEText
from email.mime.base import MIMEBase
from email import encoders
from pathlib import Path


def send_email(
    to_email: str,
    subject: str,
    body: str,
    from_email: str,
    app_password: str,
    attachment_path: Path | None = None,
) -> bool:
    """
    Send email via Gmail SMTP.
    Requires a Gmail App Password (not your main password).
    To create one: Google Account → Security → 2-Step Verification → App passwords
    """
    msg = MIMEMultipart()
    msg["From"] = from_email
    msg["To"] = to_email
    msg["Subject"] = subject

    msg.attach(MIMEText(body, "plain"))

    if attachment_path and Path(attachment_path).exists():
        with open(attachment_path, "rb") as f:
            part = MIMEBase("application", "octet-stream")
            part.set_payload(f.read())
        encoders.encode_base64(part)
        part.add_header(
            "Content-Disposition",
            f'attachment; filename="{Path(attachment_path).name}"',
        )
        msg.attach(part)

    try:
        with smtplib.SMTP_SSL("smtp.aol.com", 465) as server:
            server.login(from_email, app_password)
            server.sendmail(from_email, to_email, msg.as_string())
        print(f"  [Email] Sent to {to_email}")
        return True
    except Exception as e:
        print(f"  [Email] Failed to send to {to_email}: {e}")
        return False
