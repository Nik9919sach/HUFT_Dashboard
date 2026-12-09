"""Make the admin password hash for config.toml.

    python -m server.set_password

Type the password twice. Paste the printed line into config.toml under [admin].
"""
import getpass
import secrets
import sys

from werkzeug.security import generate_password_hash


def main():
    first = getpass.getpass("New admin password: ")
    if len(first) < 8:
        sys.exit("Use at least 8 characters.")
    if getpass.getpass("Type it again: ") != first:
        sys.exit("The two passwords are different. Nothing changed.")
    print("\nPaste these two lines into config.toml under [admin]:\n")
    print(f'password_hash = "{generate_password_hash(first)}"')
    print(f'secret_key = "{secrets.token_hex(32)}"')


if __name__ == "__main__":
    main()
