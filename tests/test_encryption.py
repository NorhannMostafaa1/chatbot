import pytest

from app.core.encryption import decrypt_value, encrypt_value


def test_roundtrip():
    secret = "super-secret-db-password"
    ciphertext = encrypt_value(secret)
    assert ciphertext != secret
    assert decrypt_value(ciphertext) == secret


def test_none_and_empty_pass_through_as_none():
    assert encrypt_value(None) is None
    assert encrypt_value("") is None
    assert decrypt_value(None) is None
    assert decrypt_value("") is None


def test_ciphertext_is_not_deterministic_but_still_decrypts():
    # Fernet includes a random IV/timestamp, so encrypting the same value
    # twice should NOT produce the same ciphertext (defends against
    # pattern-matching identical passwords across connections).
    secret = "same-password"
    c1 = encrypt_value(secret)
    c2 = encrypt_value(secret)
    assert c1 != c2
    assert decrypt_value(c1) == secret
    assert decrypt_value(c2) == secret


def test_tampered_ciphertext_fails_to_decrypt():
    from app.core.encryption import EncryptionError

    ciphertext = encrypt_value("some-password")
    tampered = ciphertext[:-4] + "abcd"
    with pytest.raises(EncryptionError):
        decrypt_value(tampered)
