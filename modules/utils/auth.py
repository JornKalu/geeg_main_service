from typing import Dict
import jwt
from fastapi import HTTPException, Security, Depends
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from pwdlib import PasswordHash
from datetime import datetime, timedelta, timezone
import dateparser
import time
from settings.config import load_env_config
from database.db import get_db
from models.users import User
from sqlalchemy.orm import Session

config = load_env_config()

def get_next_few_minutes(minutes: int = 0):
    current_time = datetime.now()
    future_time = current_time + timedelta(minutes=minutes)
    return future_time.strftime("%Y-%m-%d %H:%M:%S")

def check_if_time_as_pass_now(time_str=None):
    if time_str is None:
        return True
    if isinstance(time_str, datetime):
        dt = time_str
    else:
        raw = str(time_str).strip()
        dt = None
        for fmt in ("%Y-%m-%d %H:%M:%S", "%Y-%m-%d %H:%M:%S.%f", "%d-%m-%Y %H:%M:%S"):
            try:
                dt = datetime.strptime(raw, fmt)
                break
            except ValueError:
                continue
        if dt is None:
            dt = dateparser.parse(raw)
        if dt is None:
            return True
    if dt.tzinfo is not None:
        time_tz = int(dt.timestamp())
    else:
        time_tz = int(time.mktime(dt.timetuple()))
    return int(time.time()) >= time_tz

class AuthHandler():
    security = HTTPBearer()
    secret = config.get('secret_key')
    password_hash = PasswordHash.recommended()

    def get_password_hash(self, password: str = None):
        return self.password_hash.hash(password)

    def verify_password(self, plain_password: str = None, hashed_password: str = None):
        if not plain_password or not hashed_password or str(hashed_password).startswith("!"):
            return False
        try:
            return self.password_hash.verify(plain_password, hashed_password)
        except Exception:
            return False

    def encode_token(self, db: Session, user: Dict = None):
        if not self.secret:
            raise HTTPException(status_code=500, detail="Server authentication secret is not configured")
        user = user or {}
        now = datetime.now(timezone.utc)
        payload = {
            'exp': now + timedelta(days=365),
            'iat': now,
            'sub': str(user['id'])
        }
        token = jwt.encode(payload, self.secret, algorithm="HS256")
        if isinstance(token, bytes):
            token = token.decode('utf-8')
        return token

    def decode_token(self, db: Session, token: str = None):
        if not self.secret:
            raise HTTPException(status_code=500, detail="Server authentication secret is not configured")
        try:
            if isinstance(token, bytes):
                token = token.decode('utf-8')
            payload = jwt.decode(token, self.secret, algorithms=["HS256"])
            user_id = int(payload['sub'])

            # Lightweight column query avoids triggering heavy User selectin relationships & subqueries on every request
            user_row = (
                db.query(User.id, User.email, User.status)
                .filter(User.id == user_id, User.deleted_at.is_(None))
                .first()
            )
            if user_row is None:
                raise HTTPException(status_code=401, detail='User does not exist')
            if user_row.status == 0:
                raise HTTPException(status_code=401, detail='Account is locked')

            return {
                'id': user_row.id,
                'email': user_row.email,
            }

        except jwt.ExpiredSignatureError:
            raise HTTPException(status_code=401, detail='Signature has expired')
        except (jwt.InvalidTokenError, ValueError, KeyError):
            raise HTTPException(status_code=401, detail="Invalid token")

    def auth_wrapper(self, db: Session = Depends(get_db), auth: HTTPAuthorizationCredentials = Security(security)):
        return self.decode_token(db, auth.credentials)

