from typing import Dict, List
import logging
import firebase_admin
from firebase_admin import auth, credentials, messaging
import os

logger = logging.getLogger(__name__)

current_dir = os.path.dirname(os.path.abspath(__file__))
base_dir = os.path.abspath(os.path.join(current_dir, "../../../"))
config_path = os.path.join(base_dir, "configs", "firebase.json")


def _ensure_firebase_initialized():
    if not firebase_admin._apps:
        cred = credentials.Certificate(config_path)
        firebase_admin.initialize_app(cred)


def verify_token(token: str):
    try:
        _ensure_firebase_initialized()
        decoded_token = auth.verify_id_token(token)
        data = {
            'id': decoded_token['uid'],
            'email': decoded_token.get('email', None),
            'name': decoded_token.get('name', None),
            'picture': decoded_token.get('picture', None),
        }
        return {
            'status': True,
            'message': 'Success',
            'data': data,
        }
    except Exception as e:
        logger.exception("Firebase token verification failed")
        return {
            'status': False,
            'message': f"{type(e).__name__}: {e}",
            'data': None,
        }


def send_push(token: str, title: str, body: str, data: Dict = None):
    if token is None or token == '':
        return {
            'status': False,
            'message': 'Empty token',
            'data': None
        }
    try:
        _ensure_firebase_initialized()
        payload_data = dict(data) if data else {}
        payload_data['icon'] = "ic_notification"
        payload_data['click_action'] = "FLUTTER_NOTIFICATION_CLICK"
        message = messaging.Message(
            token=token,
            notification=messaging.Notification(
                title=title,
                body=body
            ),
            android=messaging.AndroidConfig(
                notification=messaging.AndroidNotification(
                    icon="ic_notification",
                )
            ),
            webpush=messaging.WebpushConfig(
                notification=messaging.WebpushNotification(
                    icon="https://app.upteek.com/images/upteek_logo_full_main.png",
                    badge="https://app.upteek.com/images/icon.png"
                )
            ),
            data=payload_data
        )
        response = messaging.send(message)
        return {
            'status': True,
            'message': 'Success',
            'data': response,
        }
    except Exception as e:
        logger.exception("Firebase send_push failed")
        return {
            'status': False,
            'message': f"{type(e).__name__}: {e}",
            'data': None,
        }


def send_push_multi(tokens: List[str], title: str, body: str, data: Dict = None):
    if not tokens:
        return {
            'status': False,
            'message': 'Empty token',
            'data': None
        }
    try:
        _ensure_firebase_initialized()
        payload_data = dict(data) if data else {}
        payload_data['icon'] = "ic_notification"
        payload_data['click_action'] = "FLUTTER_NOTIFICATION_CLICK"
        message = messaging.MulticastMessage(
            tokens=tokens,
            notification=messaging.Notification(
                title=title,
                body=body
            ),
            android=messaging.AndroidConfig(
                notification=messaging.AndroidNotification(
                    icon="ic_notification",
                )
            ),
            webpush=messaging.WebpushConfig(
                notification=messaging.WebpushNotification(
                    icon="https://app.upteek.com/images/upteek_logo_full_main.png",
                    badge="https://app.upteek.com/images/icon.png"
                )
            ),
            data=payload_data
        )
        response = messaging.send_each_for_multicast(message)
        resp_data = {
            "success_count": response.success_count,
            "failure_count": response.failure_count,
            "responses": [
                {"success": r.success, "message_id": r.message_id, "error": str(r.exception) if r.exception else None}
                for r in response.responses
            ],
        }
        return {
            'status': True,
            'message': 'Success',
            'data': resp_data,
        }
    except Exception as e:
        logger.exception("Firebase send_push_multi failed")
        return {
            'status': False,
            'message': f"{type(e).__name__}: {e}",
            'data': None,
        }
