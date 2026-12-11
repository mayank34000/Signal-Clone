import unittest

from app.core.security import hash_password, verify_password


class PasswordSecurityTests(unittest.TestCase):
    def test_hash_is_not_plain_password(self):
        password = "correct horse battery staple"

        self.assertNotEqual(hash_password(password), password)

    def test_correct_password_verifies(self):
        password = "correct horse battery staple"
        hashed_password = hash_password(password)

        self.assertTrue(verify_password(password, hashed_password))

    def test_incorrect_password_does_not_verify(self):
        hashed_password = hash_password("correct horse battery staple")

        self.assertFalse(verify_password("wrong password", hashed_password))

    def test_hashes_use_different_salts(self):
        password = "correct horse battery staple"

        first_hash = hash_password(password)
        second_hash = hash_password(password)

        self.assertNotEqual(first_hash, second_hash)
        self.assertTrue(verify_password(password, first_hash))
        self.assertTrue(verify_password(password, second_hash))

    def test_malformed_hash_returns_false(self):
        for malformed_hash in ("not-an-argon2-hash", "$argon2id$broken"):
            with self.subTest(hash=malformed_hash):
                self.assertFalse(verify_password("any password", malformed_hash))

    def test_non_string_password_returns_false(self):
        hashed_password = hash_password("correct horse battery staple")

        self.assertFalse(verify_password(None, hashed_password))

    def test_non_string_hash_returns_false(self):
        self.assertFalse(verify_password("any password", None))


if __name__ == "__main__":
    unittest.main()
