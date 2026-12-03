"""
Resend HTTPS email delivery service for Aarogya AI password recovery.

Render Free blocks outbound SMTP ports (25, 465, 587), so password reset emails
use Resend's HTTPS REST API (https://api.resend.com/emails) over TLS port 443.

Required environment variables for live delivery:
- RESEND_API_KEY: API key from Resend
- RESEND_FROM_EMAIL (or EMAIL_FROM): Verified sender address
  (e.g., "Aarogya AI <noreply@yourdomain.com>")

Never logs tokens, reset URLs, email addresses, or API credentials.
"""

import html
import json
import logging
import os
import ssl
import urllib.error
import urllib.request

logger = logging.getLogger("aarogya.email")

RESEND_ENDPOINT = "https://api.resend.com/emails"


def _get_verified_sender() -> str:
    return (os.getenv("RESEND_FROM_EMAIL", "") or os.getenv("EMAIL_FROM", "")).strip()


def get_email_provider_status() -> dict:
    """Report whether Resend API key and verified sender address are both configured."""
    resend_key = os.getenv("RESEND_API_KEY", "").strip()
    sender = _get_verified_sender()

    if resend_key and sender and "@" in sender:
        return {"configured": True, "provider": "resend"}
    return {"configured": False, "provider": None}


def send_password_reset_email(
    recipient_email: str,
    full_name: str,
    reset_url: str,
    expire_minutes: int = 20,
) -> dict:
    """
    Send password reset email via Resend HTTPS API.
    Returns {"configured": bool, "sent": bool, "provider": "resend" | None}.
    """
    status = get_email_provider_status()
    if not status["configured"]:
        logger.warning(
            "Password reset email skipped: RESEND_API_KEY and verified sender address "
            "(RESEND_FROM_EMAIL or EMAIL_FROM) are not both configured."
        )
        return {"configured": False, "sent": False, "provider": None}

    resend_key = os.getenv("RESEND_API_KEY", "").strip()
    from_email = _get_verified_sender()
    safe_name = (full_name or "there").strip()
    html_safe_name = html.escape(safe_name, quote=True)
    html_safe_url = html.escape(reset_url, quote=True)
    subject = "Reset Your Aarogya AI Password"

    plain_body = (
        f"Hello {safe_name},\n\n"
        "We received a request to reset your Aarogya AI account password.\n\n"
        f"Open this link to choose a new password (valid for {expire_minutes} minutes, single use):\n"
        f"{reset_url}\n\n"
        "If you did not request this change, you can safely ignore this email and your password will remain unchanged.\n\n"
        "— Aarogya AI Security Team"
    )

    html_body = f"""
    <div style="font-family: -apple-system, BlinkMacSystemFont, 'Segoe UI', Roboto, Arial, sans-serif; max-width: 560px; margin: 0 auto; padding: 24px; background: #fff7fb; border-radius: 16px;">
        <h2 style="color: #ff1493; margin: 0 0 12px;">Aarogya AI Password Reset</h2>
        <p style="color: #333; font-size: 15px; line-height: 1.6;">Hello {html_safe_name},</p>
        <p style="color: #444; font-size: 14px; line-height: 1.6;">
            We received a request to reset your Aarogya AI password. Click the button below to set a new password.
            This link expires in <strong>{expire_minutes} minutes</strong> and can only be used once.
        </p>
        <div style="margin: 24px 0; text-align: center;">
            <a href="{html_safe_url}" style="display: inline-block; background: #ff1493; color: #ffffff; text-decoration: none; padding: 14px 28px; border-radius: 12px; font-weight: 600; font-size: 15px;">
                Reset Password
            </a>
        </div>
        <p style="color: #666; font-size: 12px; line-height: 1.5; word-break: break-all;">
            If the button does not work, copy and paste this link into your browser:<br>
            {html_safe_url}
        </p>
        <hr style="border: none; border-top: 1px solid #f2d7e5; margin: 20px 0;">
        <p style="color: #777; font-size: 12px;">
            If you did not request a password reset, no action is needed. Your account remains secure.
        </p>
    </div>
    """

    try:
        payload = json.dumps({
            "from": from_email,
            "to": [recipient_email],
            "subject": subject,
            "html": html_body,
            "text": plain_body,
        }).encode("utf-8")

        req = urllib.request.Request(
            RESEND_ENDPOINT,
            data=payload,
            headers={
                "Authorization": f"Bearer {resend_key}",
                "Content-Type": "application/json",
                "User-Agent": "Aarogya-AI/2.1",
            },
            method="POST",
        )
        tls_context = ssl.create_default_context()
        with urllib.request.urlopen(req, timeout=15, context=tls_context) as resp:
            if 200 <= resp.status < 300:
                logger.info("Password reset email dispatched via Resend HTTPS API.")
                return {"configured": True, "sent": True, "provider": "resend"}
            logger.error(f"Resend API returned unexpected status {resp.status}")
            return {"configured": True, "sent": False, "provider": "resend"}
    except urllib.error.HTTPError as e:
        logger.error(f"Resend HTTPS API rejected email request with HTTP {e.code}")
        return {"configured": True, "sent": False, "provider": "resend"}
    except Exception as e:
        logger.error(f"Resend HTTPS API request failed: {type(e).__name__}")
        return {"configured": True, "sent": False, "provider": "resend"}
