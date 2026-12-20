"""API key hashing."""

from cip.auth import generate_api_key, hash_api_key


def test_generated_key_has_prefix_and_stable_hash():
    key = generate_api_key()
    assert key.startswith("cip_")
    assert hash_api_key(key) == hash_api_key(key)
    assert hash_api_key(key) != hash_api_key(key + "x")
