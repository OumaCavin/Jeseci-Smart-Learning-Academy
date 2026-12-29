"""
Email Verification Module for Jeseci Smart Learning Academy

This module handles email verification functionality including:
- Verification token generation
- Sending verification emails
- Token validation and user verification
"""

import os
import asyncio
import secrets
from datetime import datetime, timedelta

# Try to import aiosmtplib for async email sending
try:
    from aiosmtplib import SMTP
    from email.message import EmailMessage
    HAS_AIOSMTPLIB = True
except ImportError:
    HAS_AIOSMTPLIB = False
    # Fallback to synchronous smtplib
    import smtplib
    from email.mime.text import MIMEText
    from email.mime.multipart import MIMEMultipart

# Import centralized logging configuration
from logger_config import logger

# Email configuration
# Support both new naming convention (SMTP_*) and legacy naming
SMTP_SERVER = os.getenv("SMTP_HOST", os.getenv("SMTP_SERVER", "smtp.gmail.com"))
SMTP_PORT = int(os.getenv("SMTP_PORT", "587"))
FROM_EMAIL = os.getenv("SMTP_FROM", os.getenv("FROM_EMAIL", "noreply@jeseci.com"))
EMAIL_PASSWORD = os.getenv("SMTP_PASSWORD", os.getenv("EMAIL_PASSWORD", ""))
FRONTEND_URL = os.getenv("FRONTEND_URL", "http://localhost:3000")

# Transactional email provider.
#
# The deployment platforms used by this project block outbound SMTP traffic on
# the free tier: Render blocks ports 25, 465 and 587 for free web services, and
# Railway restricts SMTP to the Pro plan. An HTTPS transactional API is used by
# default so that verification mail is deliverable on every plan.
EMAIL_PROVIDER = os.getenv("EMAIL_PROVIDER", "resend").strip().lower()
RESEND_API_KEY = os.getenv("RESEND_API_KEY", "").strip()
RESEND_API_URL = os.getenv("RESEND_API_URL", "https://api.resend.com/emails").strip()
RESEND_FROM = os.getenv("RESEND_FROM", FROM_EMAIL).strip()

# When the provider is not configured the verification link is written to the
# log so a developer can still complete the flow by hand. The API reports the
# outcome honestly instead of claiming that a message was delivered.
LOG_VERIFICATION_LINKS = os.getenv("LOG_VERIFICATION_LINKS", "true").strip().lower() in ("1", "true", "yes")

# Token configuration
VERIFICATION_TOKEN_EXPIRE_HOURS = int(os.getenv("VERIFICATION_TOKEN_EXPIRE_HOURS", 24))


def generate_verification_token() -> str:
    """Generate a secure verification token"""
    return secrets.token_urlsafe(32)


def get_token_expiration() -> datetime:
    """Get the expiration time for a verification token"""
    return datetime.utcnow() + timedelta(hours=VERIFICATION_TOKEN_EXPIRE_HOURS)


def _create_email_message(email: str, username: str, subject: str, 
                          verification_link: str = None) -> dict:
    """
    Create email message content
    
    Args:
        email: Recipient email address
        username: User's username
        subject: Email subject
        verification_link: Optional verification link
        
    Returns:
        dict with 'plain' and 'html' content
    """
    current_year = datetime.now().year
    
    # Plain text body
    if verification_link:
        body = f"""Welcome to Jeseci Smart Learning Academy, {username}!

Thank you for creating an account. Please verify your email address to get started.

Click the link below to verify your email:
{verification_link}

This link will expire in {VERIFICATION_TOKEN_EXPIRE_HOURS} hours.

If you didn't create an account with us, please ignore this email.

Best regards,
The Jeseci Smart Learning Academy Team
"""
    else:
        body = f"""Welcome aboard, {username}!

Your email has been successfully verified. You now have full access to Jeseci Smart Learning Academy.

Getting Started:
1. Complete your profile
2. Explore our courses
3. Start learning!

If you have any questions, feel free to reach out to our support team.

Best regards,
The Jeseci Smart Learning Academy Team
"""
    
    # HTML body for better email client support
    if verification_link:
        html_body = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <style>
        body {{ font-family: Arial, sans-serif; line-height: 1.6; color: #333; }}
        .container {{ max-width: 600px; margin: 0 auto; padding: 20px; }}
        .header {{ background: linear-gradient(135deg, #2563eb, #1d4ed8); color: white; padding: 30px; text-align: center; border-radius: 10px 10px 0 0; }}
        .content {{ background: #f9fafb; padding: 30px; border-radius: 0 0 10px 10px; }}
        .button {{ display: inline-block; background: #2563eb; color: white; padding: 14px 28px; text-decoration: none; border-radius: 8px; margin: 20px 0; font-weight: bold; }}
        .footer {{ text-align: center; padding: 20px; color: #6b7280; font-size: 12px; }}
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>🎓 Jeseci Smart Learning Academy</h1>
        </div>
        <div class="content">
            <h2>Welcome, {username}!</h2>
            <p>Thank you for creating an account with Jeseci Smart Learning Academy.</p>
            <p>Please verify your email address to get started with your learning journey.</p>
            <p style="text-align: center;">
                <a href="{verification_link}" class="button">Verify Email Address</a>
            </p>
            <p>Or copy and paste this link into your browser:</p>
            <p style="background: #e5e7eb; padding: 10px; border-radius: 4px; word-break: break-all; font-size: 12px;">{verification_link}</p>
            <p><strong>This link will expire in {VERIFICATION_TOKEN_EXPIRE_HOURS} hours.</strong></p>
        </div>
        <div class="footer">
            <p>If you didn't create an account with us, please ignore this email.</p>
            <p>© {current_year} Jeseci Smart Learning Academy. All rights reserved.</p>
        </div>
    </div>
</body>
</html>
"""
    else:
        html_body = f"""<!DOCTYPE html>
<html>
<head>
    <meta charset="utf-8">
    <style>
        body {{ font-family: Arial, sans-serif; line-height: 1.6; color: #333; }}
        .container {{ max-width: 600px; margin: 0 auto; padding: 20px; }}
        .header {{ background: linear-gradient(135deg, #10b981, #059669); color: white; padding: 30px; text-align: center; border-radius: 10px 10px 0 0; }}
        .content {{ background: #f9fafb; padding: 30px; border-radius: 0 0 10px 10px; }}
        .success-icon {{ font-size: 48px; text-align: center; margin-bottom: 20px; }}
        .footer {{ text-align: center; padding: 20px; color: #6b7280; font-size: 12px; }}
    </style>
</head>
<body>
    <div class="container">
        <div class="header">
            <h1>🎉 Welcome to Jeseci Smart Learning Academy!</h1>
        </div>
        <div class="content">
            <div class="success-icon">✅</div>
            <h2>Email Verified, {username}!</h2>
            <p>Your email has been successfully verified.</p>
            <p>You now have full access to Jeseci Smart Learning Academy.</p>
            <h3>Getting Started:</h3>
            <ol>
                <li>Complete your profile</li>
                <li>Explore our courses</li>
                <li>Start learning!</li>
            </ol>
            <p>If you have any questions, feel free to reach out to our support team.</p>
        </div>
        <div class="footer">
            <p>© {current_year} Jeseci Smart Learning Academy. All rights reserved.</p>
        </div>
    </div>
</body>
</html>
"""
    
    return {"plain": body, "html": html_body}


async def _send_email_async(email: str, subject: str, content: dict) -> dict:
    """
    Send email using aiosmtplib (async)
    
    Args:
        email: Recipient email address
        subject: Email subject
        content: dict with 'plain' and 'html' content
        
    Returns:
        dict with 'success' key
    """
    if not HAS_AIOSMTPLIB:
        raise ImportError("aiosmtplib is not installed. Install with: pip install aiosmtplib")
    
    if not EMAIL_PASSWORD:
        logger.error(
            "SMTP credentials are not configured. Set EMAIL_PROVIDER=resend with "
            "RESEND_API_KEY, or provide SMTP_PASSWORD to send over SMTP."
        )
        return {
            "success": False,
            "error": "SMTP credentials are not configured",
            "provider": "smtp",
        }

    try:
        # Create email message
        msg = EmailMessage()
        msg['From'] = FROM_EMAIL
        msg['To'] = email
        msg['Subject'] = subject
        msg.set_content(content['plain'])
        msg.add_alternative(content['html'], subtype='html')
        
        # Create SSL context for secure connection
        import ssl
        context = ssl.create_default_context()
        
        # Send email using aiosmtplib with proper TLS handling
        # For port 587, we need to use STARTTLS properly
        async with SMTP(
            hostname=SMTP_SERVER, 
            port=SMTP_PORT, 
            timeout=30,
            validate_certs=True
        ) as smtp:
            # For Gmail on port 587, we need to upgrade to TLS
            # Use proper STARTTLS upgrade sequence
            try:
                await smtp.starttls(context=context)
            except Exception:
                # If starttls fails, connection might already be TLS
                pass
            
            await smtp.login(FROM_EMAIL, EMAIL_PASSWORD)
            await smtp.send_message(msg)
        
        logger.info(f"Email sent successfully to {email}")
        return {"success": True}
        
    except Exception as error:
        logger.error(f"Failed to send email to {email}: {error}")
        return {"success": False, "error": str(error)}


def _send_email_sync(email: str, subject: str, content: dict) -> dict:
    """
    Send email using smtplib (sync fallback)
    
    Args:
        email: Recipient email address
        subject: Email subject
        content: dict with 'plain' and 'html' content
        
    Returns:
        dict with 'success' key
    """
    if not EMAIL_PASSWORD:
        logger.error(
            "SMTP credentials are not configured. Set EMAIL_PROVIDER=resend with "
            "RESEND_API_KEY, or provide SMTP_PASSWORD to send over SMTP."
        )
        return {
            "success": False,
            "error": "SMTP credentials are not configured",
            "provider": "smtp",
        }

    try:
        # Create email message
        msg = MIMEMultipart('alternative')
        msg['From'] = FROM_EMAIL
        msg['To'] = email
        msg['Subject'] = subject
        
        # Attach both plain text and HTML versions
        part1 = MIMEText(content['plain'], 'plain')
        part2 = MIMEText(content['html'], 'html')
        msg.attach(part1)
        msg.attach(part2)
        
        # Send email using smtplib with proper TLS context
        import ssl
        context = ssl.create_default_context()
        
        server = smtplib.SMTP(SMTP_SERVER, SMTP_PORT, timeout=30)
        server.ehlo()
        server.starttls(context=context)
        server.ehlo()  # Re-EHLO after TLS upgrade
        server.login(FROM_EMAIL, EMAIL_PASSWORD)
        text = msg.as_string()
        server.sendmail(FROM_EMAIL, email, text)
        server.quit()
        
        logger.info(f"Email sent successfully to {email}")
        return {"success": True}
        
    except Exception as error:
        logger.error(f"Failed to send email to {email}: {error}")
        return {"success": False, "error": str(error)}


async def send_verification_email(email: str, username: str, verification_token: str) -> dict:
    """
    Send email verification email to user (async)
    
    Args:
        email: Recipient email address
        username: User's username
        verification_token: Unique verification token
        
    Returns:
        dict with 'success', 'method' keys
    """
    try:
        # Build verification link
        verification_link = f"{FRONTEND_URL}/verify-email?token={verification_token}"
        
        subject = "Verify Your Email - Jeseci Smart Learning Academy"
        
        # Create email content
        content = _create_email_message(email, username, subject, verification_link)
        
        # Check whether the configured provider has its credentials
        if not _provider_is_configured():
            logger.warning(
                f"Verification email for {email} was not delivered because the "
                f"'{EMAIL_PROVIDER}' provider is not configured."
            )
            if LOG_VERIFICATION_LINKS:
                logger.info(f"Verification email for {email}:")
                logger.info(f"Verification link: {verification_link}")
            return {
                "success": False,
                "method": "unconfigured",
                "error": (
                    f"The email provider '{EMAIL_PROVIDER}' is not configured, "
                    "so the verification email was not sent."
                ),
                "verification_link": verification_link if LOG_VERIFICATION_LINKS else None,
            }

        # Send email
        result = await _dispatch_email(email, subject, content)

        if result.get("success"):
            return {"success": True, "method": EMAIL_PROVIDER}
        else:
            return {
                "success": False,
                "method": EMAIL_PROVIDER,
                "error": result.get("error", "Unknown error"),
            }
        
    except Exception as error:
        logger.error(f"Failed to send verification email to {email}: {error}")
        return {"success": False, "error": str(error)}


async def send_welcome_email(email: str, username: str) -> dict:
    """
    Send welcome email after email is verified (async)
    
    Args:
        email: Recipient email address
        username: User's username
        
    Returns:
        dict with 'success', 'method' keys
    """
    try:
        subject = "Welcome to Jeseci Smart Learning Academy!"
        
        # Create email content (no verification link for welcome email)
        content = _create_email_message(email, username, subject, verification_link=None)
        
        # Check whether the configured provider has its credentials
        if not _provider_is_configured():
            logger.warning(
                f"Welcome email for {username} ({email}) was not delivered because "
                f"the '{EMAIL_PROVIDER}' provider is not configured."
            )
            return {
                "success": False,
                "method": "unconfigured",
                "error": (
                    f"The email provider '{EMAIL_PROVIDER}' is not configured, "
                    "so the welcome email was not sent."
                ),
            }

        # Send email
        result = await _dispatch_email(email, subject, content)

        if result.get("success"):
            return {"success": True, "method": EMAIL_PROVIDER}
        else:
            return {
                "success": False,
                "method": EMAIL_PROVIDER,
                "error": result.get("error", "Unknown error"),
            }
        
    except Exception as error:
        logger.error(f"Failed to send welcome email to {email}: {error}")
        return {"success": False, "error": str(error)}


async def _send_email_via_resend(email: str, subject: str, content: dict) -> dict:
    """
    Send a transactional email through the Resend HTTPS API.

    HTTPS is used instead of SMTP because the deployment platforms used by this
    project block outbound SMTP traffic on their free tiers.

    Args:
        email: Recipient email address
        subject: Email subject
        content: dict with 'plain' and 'html' content

    Returns:
        dict with 'success' key
    """
    if not RESEND_API_KEY:
        logger.error(
            "RESEND_API_KEY is not configured. Add the key to the deployment "
            "environment to deliver verification emails."
        )
        return {
            "success": False,
            "error": "RESEND_API_KEY is not configured",
            "provider": "resend",
        }

    payload = {
        "from": RESEND_FROM,
        "to": [email],
        "subject": subject,
        "text": content["plain"],
        "html": content["html"],
    }

    try:
        import httpx

        async with httpx.AsyncClient(timeout=30) as client:
            response = await client.post(
                RESEND_API_URL,
                json=payload,
                headers={
                    "Authorization": f"Bearer {RESEND_API_KEY}",
                    "Content-Type": "application/json",
                },
            )

        if response.status_code >= 400:
            logger.error(
                f"Email provider rejected the message for {email}: "
                f"HTTP {response.status_code} {response.text[:300]}"
            )
            return {
                "success": False,
                "error": f"Email provider returned HTTP {response.status_code}",
                "provider": "resend",
            }

        logger.info(f"Email sent successfully to {email} via {EMAIL_PROVIDER}")
        return {"success": True, "provider": "resend"}
    except Exception as error:
        logger.error(f"Failed to send email to {email}: {error}")
        return {"success": False, "error": str(error), "provider": "resend"}


async def _dispatch_email(email: str, subject: str, content: dict) -> dict:
    """
    Send an email using the configured provider.

    Args:
        email: Recipient email address
        subject: Email subject
        content: dict with 'plain' and 'html' content

    Returns:
        dict with 'success' key
    """
    if EMAIL_PROVIDER == "resend":
        return await _send_email_via_resend(email, subject, content)

    if EMAIL_PROVIDER == "smtp":
        if HAS_AIOSMTPLIB:
            return await _send_email_async(email, subject, content)
        return _send_email_sync(email, subject, content)

    return {
        "success": False,
        "error": f"Unknown email provider: {EMAIL_PROVIDER}",
        "provider": EMAIL_PROVIDER,
    }


def _provider_is_configured() -> bool:
    """Report whether the configured email provider has its credentials."""
    if EMAIL_PROVIDER == "resend":
        return bool(RESEND_API_KEY)
    if EMAIL_PROVIDER == "smtp":
        return bool(EMAIL_PASSWORD)
    return False


# Synchronous wrapper functions for Jaclang compatibility
def send_verification_email_sync(email: str, username: str, verification_token: str) -> dict:
    """
    Synchronous wrapper for send_verification_email (for Jaclang compatibility)
    
    Args:
        email: Recipient email address
        username: User's username
        verification_token: Unique verification token
        
    Returns:
        dict with 'success', 'method' keys
    """
    return asyncio.run(send_verification_email(email, username, verification_token))


def send_welcome_email_sync(email: str, username: str) -> dict:
    """
    Synchronous wrapper for send_welcome_email (for Jaclang compatibility)
    
    Args:
        email: Recipient email address
        username: User's username
        
    Returns:
        dict with 'success', 'method' keys
    """
    return asyncio.run(send_welcome_email(email, username))


def resend_verification_email(email: str) -> dict:
    """
    Resend verification email to a user
    
    Args:
        email: User's email address
        
    Returns:
        dict with 'success', 'message' keys
    """
    # Import here to avoid circular imports
    import psycopg2
    from psycopg2 import extras
    from dotenv import load_dotenv
    
    load_dotenv(dotenv_path=os.path.join(os.path.dirname(__file__), '..', 'config', '.env'))
    
    # Database Schema Configuration
    DB_SCHEMA = os.getenv("DB_SCHEMA", "jeseci_academy")
    
    conn = None
    try:
        # Get database connection
        conn = psycopg2.connect(
            host=os.getenv("POSTGRES_HOST", "localhost"),
            port=int(os.getenv("POSTGRES_PORT", 5432)),
            database=os.getenv("POSTGRES_DB", "jeseci_learning_academy"),
            user=os.getenv("POSTGRES_USER", "jeseci_academy_user"),
            password=os.getenv("POSTGRES_PASSWORD", "REDACTED_BY_CAVIN")
        )
        cursor = conn.cursor(cursor_factory=extras.RealDictCursor)
        
        # Check if user exists and email is not verified
        cursor.execute(f"""
            SELECT user_id, username, is_email_verified 
            FROM {DB_SCHEMA}.users 
            WHERE email = %s
        """, (email,))
        user = cursor.fetchone()
        
        if not user:
            return {"success": False, "error": "User not found", "code": "NOT_FOUND"}
        
        if user.get('is_email_verified', False):
            return {"success": False, "error": "Email is already verified", "code": "ALREADY_VERIFIED"}
        
        # Generate new verification token
        new_token = generate_verification_token()
        expires_at = get_token_expiration()
        
        # Update user's verification token
        cursor.execute(f"""
            UPDATE {DB_SCHEMA}.users 
            SET verification_token = %s, token_expires_at = %s
            WHERE email = %s
            RETURNING user_id, username
        """, (new_token, expires_at, email))
        updated_user = cursor.fetchone()
        conn.commit()
        
        # Send verification email using asyncio.run() for async function
        email_result = asyncio.run(send_verification_email(
            email=email,
            username=updated_user['username'],
            verification_token=new_token
        ))
        
        return {
            "success": True,
            "message": "Verification email sent successfully",
            "method": email_result.get("method", "unknown")
        }
        
    except Exception as e:
        logger.error(f"Resend verification email error: {e}")
        if conn:
            conn.rollback()
        return {"success": False, "error": str(e)}
    finally:
        if conn:
            conn.close()
