import os
import unittest
from unittest.mock import patch
from cryptography.fernet import Fernet, InvalidToken
from session_crypto import session_cipher


class SessionCryptoTests(unittest.TestCase):
    def test_missing_key(self):
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(RuntimeError):
                session_cipher()

    def test_invalid_key(self):
        with patch.dict(os.environ, {'BRANCHLENS_SESSION_KEY': 'invalid'}):
            with self.assertRaises(ValueError):
                session_cipher()

    def test_round_trip_and_wrong_key(self):
        with patch.dict(os.environ, {'BRANCHLENS_SESSION_KEY': Fernet.generate_key().decode()}):
            cipher = session_cipher()
            token = b'example-oauth-token'
            encrypted = cipher.encrypt(token)
            self.assertNotIn(token, encrypted)
            self.assertEqual(cipher.decrypt(encrypted), token)
            with self.assertRaises(InvalidToken):
                Fernet(Fernet.generate_key()).decrypt(encrypted)


if __name__ == '__main__':
    unittest.main()
