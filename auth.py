import hashlib
import hmac
import os 
import time
import jwt
from dotenv import load_dotenv

load_dotenv()

SECRET = os.getenv('JWTSECRET')
if not SECRET :
    raise ValueError('JWT_SECRET not found. Add it to your .env file.')

COOKIE_NAME = "session"
SESSION_HOURS = 8
COOKIE_SECURE = os.getenv("COOKIE_SECURE") == "1" 

def hash_password(password : str) -> str:
    salt = os.urandom(16)
    key = hashlib.scrypt(password.encode() , salt=salt ,n=2**14, r=8, p=1 )
    return f'{salt.hex()}:{key.hex()}'

def verify_password(password : str , stored : str) -> bool:
    salt_hex , key_hex = stored.split(":")
    key = hashlib.scrypt(password.encode(), salt= bytes.fromhex(salt_hex) , n = 2**14, r=8, p=1)
    return hmac.compare_digest(key.hex() , key_hex)

DUMMY_PASSWORD = hash_password("not-a-real-password")

def make_token(emp_id : str)->str:
    now = int(time.time())
    return jwt.encode({'sub':emp_id,
                       'iat':now,
                       'exp':now + SESSION_HOURS * 3600},
                       SECRET , algorithm='HS256')

def read_token(token: str) -> str | None:
    try:
        return jwt.decode(token, SECRET, algorithms=["HS256"])["sub"]
    except jwt.PyJWTError as exc:
        print("DEBUG token rejected:", repr(exc))
        return None