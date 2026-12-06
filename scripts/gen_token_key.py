"""Print a new TOKEN_ENCRYPTION_KEY line for .env: `just gen-token-key`.

The key encrypts the stored Google token (Fernet). Changing it later makes the stored token
unreadable, and Settings asks you to connect Google again.
"""

from cryptography.fernet import Fernet


def main() -> None:
    print(f"TOKEN_ENCRYPTION_KEY='{Fernet.generate_key().decode('ascii')}'")


if __name__ == "__main__":
    main()
