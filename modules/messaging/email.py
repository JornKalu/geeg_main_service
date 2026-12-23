from functools import lru_cache
from html import escape as html_escape
import logging
from typing import List
import requests
import os
from settings.config import load_env_config

logger = logging.getLogger(__name__)
config = load_env_config()
EMAIL_TIMEOUT = (5, 15)


@lru_cache(maxsize=1)
def _load_notification_template() -> str:
    current_dir = os.path.dirname(os.path.abspath(__file__))
    base_dir = os.path.abspath(os.path.join(current_dir, "../../"))
    template_path = os.path.join(base_dir, "templates", "notifications.html")
    with open(template_path, "r", encoding="utf-8") as file:
        return file.read()


def send_to_smtp2go(subject: str = None, recipients: str = None, text: str = None, html: str = None, attachments: List = None):
    attachments = attachments or []
    api_key = config.get('smtp2go_key')
    base_url = config.get('smtp2go_url') or ''
    sender_name = config.get('smtp2go_name') or 'Geeg'
    sender_addr = config.get('smtp2go_address') or ''
    url = base_url + "email/send"
    headers = {"Content-Type": "application/json"}
    data = {
        "api_key": api_key,
        "sender": f"{sender_name} <{sender_addr}>",
        "to": [recipients],
        "subject": subject,
        "text_body": text,
        "html_body": html,
        "attachments": attachments,
    }
    try:
        response = requests.post(url=url, headers=headers, json=data, timeout=EMAIL_TIMEOUT)
        try:
            return response.json()
        except ValueError:
            return {"status": False, "status_code": response.status_code, "message": response.text}
    except requests.RequestException as e:
        logger.exception("SMTP2GO request failed")
        return {"status": False, "message": str(e)}


def send_to_mailtrap(subject: str = None, recipient: str = None, recipient_name: str = None, text: str = None, html: str = None, attachments: List = None):
    attachments = attachments or []
    api_key = config.get('mailtrap_api_key')
    url = (config.get('mailtrap_url') or '') + "send"
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    data = {
        "from": {"email": config.get('mailtrap_from_email'), "name": config.get('mailtrap_from_name')},
        "to": [{"email": recipient, "name": recipient_name}],
        "subject": subject,
        "text": text,
        "html": html,
        "category": "Upteek Email",
    }
    if len(attachments) > 0:
        data['attachments'] = attachments
    try:
        response = requests.post(url, json=data, headers=headers, timeout=EMAIL_TIMEOUT)
        if response.status_code == 200:
            return {
                'status': True,
                'message': 'Success',
                'data': response.json(),
            }
        else:
            return {
                'status': False,
                'message': f"Failed to send email: {response.status_code} - {response.text}",
                'data': None,
            }
    except Exception as e:
        return {
            'status': False,
            'message': f"An error occurred: {e}",
            'data': None,
        }


def get_notification_string(title: str = None, sub_title: str = None, recipient_name: str = None, body: str = None, foot: str = None):
    safe_title = html_escape(str(title or ""))
    safe_sub_title = html_escape(str(sub_title or ""))
    safe_recipient_name = html_escape(str(recipient_name or ""))
    safe_body = str(body or "")
    safe_foot = html_escape(str(foot or ""))
    html = _load_notification_template()
    if html != "":
        html = html.replace("@title@", safe_title)
        html = html.replace("@sub_title@", safe_sub_title)
        html = html.replace("@recipient_name@", safe_recipient_name)
        html = html.replace("@body@", safe_body)
        html = html.replace("@foot@", safe_foot)
    return html


def send_to_resend(subject: str = None, recipients: str = None, text: str = None, html: str = None, attachments: List = None):
    api_key = config.get('resend_api_key')
    if not api_key:
        logger.error("RESEND_API_KEY is not configured")
        return {"status": False, "message": "RESEND_API_KEY is not configured", "data": None}

    from_addr = config.get('resend_from')
    if not from_addr:
        from_name = config.get('resend_from_name') or 'Geeg'
        from_email = config.get('resend_from_email') or ''
        from_addr = f"{from_name} <{from_email}>" if from_email else ""

    if not from_addr:
        logger.error("RESEND sender address is not configured")
        return {"status": False, "message": "Resend sender address is not configured", "data": None}

    to_list = recipients if isinstance(recipients, list) else [recipients]
    headers = {
        "Authorization": f"Bearer {api_key}",
        "Content-Type": "application/json",
    }
    data = {
        "from": from_addr,
        "to": to_list,
        "subject": subject or "",
        "text": text or "",
        "html": html or "",
    }
    if attachments:
        data["attachments"] = attachments

    try:
        response = requests.post("https://api.resend.com/emails", headers=headers, json=data, timeout=EMAIL_TIMEOUT)
        try:
            resp_json = response.json()
        except ValueError:
            resp_json = {"message": response.text}

        if 200 <= response.status_code < 300 and resp_json.get("id"):
            return {"status": True, "message": "Success", "data": resp_json}

        logger.error("Resend API error (%s): %s", response.status_code, resp_json)
        return {
            "status": False,
            "status_code": response.status_code,
            "message": resp_json.get("message") or "Failed to send email via Resend",
            "data": resp_json,
        }
    except requests.RequestException as e:
        logger.exception("Resend request failed")
        return {"status": False, "message": str(e), "data": None}


def send_email(subject: str = None, recipients: str = None, recipient_name: str = None, title: str = None, sub_title: str = None, body: str = None, foot: str = None, attachments: List = None):
    text = f"{title or ''}\n{body or ''}\n{foot or ''}"
    html = get_notification_string(title=title, sub_title=sub_title, recipient_name=recipient_name, body=body, foot=foot)
    return send_to_resend(subject=subject, recipients=recipients, text=text, html=html, attachments=attachments)
    # return send_to_smtp2go(subject=subject, recipients=recipients, text=text, html=html, attachments=attachments)
    # return send_to_mailtrap(subject=subject, recipient=recipients, text=text, html=html, attachments=attachments)


def e_send_token(username: str = None, email: str = None, token: str = None, minutes: int = 0):
    title = "New Token"
    sub_title = "Temporary token"
    msg = f"Use the code below to complete your action:<br><br>{html_escape(str(token or ''))}<br><br>The above token expires in {int(minutes)} minutes<br>If you didn't originate this please reach out to our support team at techsupport@geeg.com</p>"
    footnote = "💕 & ✨, Geeg."
    return send_email(subject=title, recipients=email, title=title, sub_title=sub_title, recipient_name=username, body=msg, foot=footnote)


def e_notification(email: str = None, title: str = None, sub_title: str = None, recipient_name: str = None, msg: str = None):
    body = f"<p>{html_escape(str(msg or ''))}</p>"
    footnote = "💕 & ✨, Geeg."
    return send_email(subject=title, recipients=email, title=title, sub_title=sub_title, recipient_name=recipient_name, body=body, foot=footnote)
