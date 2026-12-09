"""Encrypt OAuth credentials with a deployment-managed Fernet key."""
import os
from cryptography.fernet import Fernet


def session_cipher():
    key = os.environ.get('BRANCHLENS_SESSION_KEY')
    if not key:
        raise RuntimeError('BRANCHLENS_SESSION_KEY is required in live mode')
    return Fernet(key.encode('ascii'))
