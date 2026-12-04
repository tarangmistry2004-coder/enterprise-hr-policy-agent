
from auth import hash_password
from db import init_db , set_password_hash

DEMO_PASSWORDS = {"E1042": "asha-demo-1", "E2001": "rahul-demo-1", "E3001": "meera-demo-1"}

init_db()
for emp_id, password in DEMO_PASSWORDS.items():
    set_password_hash(emp_id, hash_password(password))
print("Demo users created:", ", ".join(DEMO_PASSWORDS))