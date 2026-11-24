"""Create the two secrets a deployment needs.

    python scripts/generate_secrets.py

Writes tool-private-key.pem (the tool's LTI signing key) and prints a
SESSION_SECRET. Store both in your secret manager, then delete the file.
"""

import secrets
from pathlib import Path

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa

key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
pem = key.private_bytes(
    serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
)
out = Path("tool-private-key.pem")
out.write_bytes(pem)
out.chmod(0o600)
print(f"Wrote {out} (TOOL_PRIVATE_KEY)")
print(f"SESSION_SECRET={secrets.token_urlsafe(48)}")
