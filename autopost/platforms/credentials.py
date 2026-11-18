"""Store optional account credentials in Windows Credential Manager."""
import json

SERVICE = "AutopostTikTok"


def read_credentials(account_id):
    from keyring.backends.Windows import WinVaultKeyring

    stored = WinVaultKeyring().get_password(SERVICE, str(account_id))
    return tuple(json.loads(stored)) if stored else None


def save_credentials(account_id, username, password):
    from keyring.backends.Windows import WinVaultKeyring

    backend = WinVaultKeyring()
    key = str(account_id)
    if username and password:
        backend.set_password(SERVICE, key, json.dumps([username, password]))
    elif backend.get_password(SERVICE, key):
        backend.delete_password(SERVICE, key)
