"""Print a new VAPID key pair for Web Push, as .env lines. Run once: `just gen-vapid`.

Changing the keys later invalidates every phone's push subscription (each one has to tap
Enable push again), so keep them with your other secrets.
"""

import base64

from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ec


def b64url(data: bytes) -> str:
    return base64.urlsafe_b64encode(data).rstrip(b"=").decode("ascii")


def vapid_pair() -> tuple[str, str]:
    """(public, private) keys, base64url without padding."""
    key = ec.generate_private_key(ec.SECP256R1())
    private_raw = key.private_numbers().private_value.to_bytes(32, "big")
    public_raw = key.public_key().public_bytes(
        serialization.Encoding.X962, serialization.PublicFormat.UncompressedPoint
    )
    return b64url(public_raw), b64url(private_raw)


def main() -> None:
    public, private = vapid_pair()
    print(f"VAPID_PUBLIC_KEY='{public}'")
    print(f"VAPID_PRIVATE_KEY='{private}'")
    print("# and your contact address, e.g. VAPID_SUBJECT='mailto:you@example.com'")


if __name__ == "__main__":
    main()
