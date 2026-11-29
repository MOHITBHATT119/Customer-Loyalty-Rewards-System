"""Small helpers for codes and passwords.

Box codes are never stored in plain text.  They are high-entropy random
strings, so a one-way SHA-256 digest is enough to verify them while making a
database leak useless to an attacker.
"""

import hashlib
import secrets

# Ambiguous characters (I, O, 0, 1) are left out so codes are easy to type
# from a box printout.
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"


def _block(length):
    return "".join(secrets.choice(ALPHABET) for _ in range(length))


def generate_box_code():
    """Return a code shaped like ABCD-EFGH-JKLM."""
    return "-".join(_block(4) for _ in range(3))


def generate_redemption_code():
    """Return a human-readable code for a redeemed reward."""
    return "RDM-" + "-".join(_block(4) for _ in range(2))


def normalize_code(raw):
    """Strip punctuation and case so customers can type codes flexibly."""
    return "".join(ch for ch in str(raw or "").upper() if ch.isalnum())


def hash_code(raw):
    return hashlib.sha256(normalize_code(raw).encode("utf-8")).hexdigest()


def code_hint(raw):
    normalized = normalize_code(raw)
    return normalized[-4:] if len(normalized) >= 4 else normalized
