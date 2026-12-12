"""Generate case-sensitive aliases without selecting from a predictable sequence."""

import secrets
import string

ALPHABET = string.ascii_letters + string.digits


def generate_rand_token(num: int = 8) -> str:
    return "".join(secrets.choice(ALPHABET) for _ in range(num))
