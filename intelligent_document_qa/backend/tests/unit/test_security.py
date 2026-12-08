import time
import unittest

import jwt

from app.core import security
from app.core.config import settings
from app.core.ratelimit import FailureLimiter


class PasswordHashTests(unittest.TestCase):
    def test_hash_is_salted_and_verifiable(self):
        h1 = security.hash_password("Passw0rd!x")
        h2 = security.hash_password("Passw0rd!x")
        self.assertNotEqual(h1, h2)  # 每次盐不同
        self.assertTrue(h1.startswith("scrypt$"))
        self.assertNotIn("Passw0rd", h1)  # 不含明文
        self.assertTrue(security.verify_password("Passw0rd!x", h1))
        self.assertFalse(security.verify_password("passw0rd!x", h1))

    def test_malformed_hash_is_rejected_not_raised(self):
        for bad in ("", "plain", "scrypt$1$2", "bcrypt$a$b$c$d$e", "scrypt$x$y$z$!!$!!"):
            self.assertFalse(security.verify_password("anything", bad), bad)

    def test_unicode_password(self):
        h = security.hash_password("密码Pass123")
        self.assertTrue(security.verify_password("密码Pass123", h))


class JwtTests(unittest.TestCase):
    def test_roundtrip(self):
        token = security.create_access_token("user-1", 3)
        payload = security.decode_access_token(token)
        self.assertEqual(payload["sub"], "user-1")
        self.assertEqual(payload["tv"], 3)

    def test_expired_token_rejected(self):
        token = security.create_access_token("user-1", 0, expires_minutes=-1)
        with self.assertRaises(jwt.ExpiredSignatureError):
            security.decode_access_token(token)

    def test_tampered_or_wrong_key_rejected(self):
        token = security.create_access_token("user-1", 0)
        with self.assertRaises(jwt.PyJWTError):
            security.decode_access_token(token[:-2] + ("AA" if token[-2:] != "AA" else "BB"))
        forged = jwt.encode({"sub": "user-1", "exp": time.time() + 600}, "another-key-for-jwt-unit-test-32bytes", algorithm="HS256")
        with self.assertRaises(jwt.InvalidSignatureError):
            security.decode_access_token(forged)

    def test_alg_none_rejected(self):
        forged = jwt.encode({"sub": "u", "exp": time.time() + 600}, key=None, algorithm="none")
        with self.assertRaises(jwt.PyJWTError):
            security.decode_access_token(forged)

    def test_missing_sub_rejected(self):
        token = jwt.encode({"exp": time.time() + 600}, settings.secret_key, algorithm=settings.jwt_algorithm)
        with self.assertRaises(jwt.PyJWTError):
            security.decode_access_token(token)


class LimiterTests(unittest.TestCase):
    def test_blocks_after_max_and_resets(self):
        lim = FailureLimiter(3, 60)
        for _ in range(2):
            lim.record_failure("k")
        self.assertFalse(lim.blocked("k"))
        lim.record_failure("k")
        self.assertTrue(lim.blocked("k"))
        self.assertGreater(lim.retry_after("k"), 0)
        self.assertFalse(lim.blocked("other"))
        lim.reset("k")
        self.assertFalse(lim.blocked("k"))

    def test_window_expiry(self):
        lim = FailureLimiter(1, 0.05)
        lim.record_failure("k")
        self.assertTrue(lim.blocked("k"))
        time.sleep(0.08)
        self.assertFalse(lim.blocked("k"))


if __name__ == "__main__":
    unittest.main()
