"""The test account in the Windows Credential Manager. Only Vans saves it (python -m hands_on save).

It uses ctypes and no package, because students get pyproject.toml and must not get a package for this."""

from __future__ import annotations

import ctypes
from ctypes import wintypes
from dataclasses import dataclass, field

TARGET = "VCStage hands-on test"   # the name of the entry in the Credential Manager
GENERIC, THIS_COMPUTER = 1, 2      # CRED_TYPE_GENERIC, CRED_PERSIST_LOCAL_MACHINE
NOT_FOUND = 1168                   # ERROR_NOT_FOUND


@dataclass(frozen=True)
class Account:
    base_url: str   # saved with the password, so the password goes to no other address
    email: str
    password: str = field(repr=False)


class _Credential(ctypes.Structure):   # CREDENTIALW
    _fields_ = [("Flags", wintypes.DWORD), ("Type", wintypes.DWORD), ("TargetName", wintypes.LPWSTR),
                ("Comment", wintypes.LPWSTR), ("LastWritten", wintypes.FILETIME),
                ("CredentialBlobSize", wintypes.DWORD), ("CredentialBlob", ctypes.c_void_p),
                ("Persist", wintypes.DWORD), ("AttributeCount", wintypes.DWORD), ("Attributes", ctypes.c_void_p),
                ("TargetAlias", wintypes.LPWSTR), ("UserName", wintypes.LPWSTR)]


_windows = ctypes.WinDLL("advapi32", use_last_error=True)
_windows.CredReadW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD,
                               ctypes.POINTER(ctypes.POINTER(_Credential))]
_windows.CredWriteW.argtypes = [ctypes.POINTER(_Credential), wintypes.DWORD]
_windows.CredDeleteW.argtypes = [wintypes.LPCWSTR, wintypes.DWORD, wintypes.DWORD]
_windows.CredFree.argtypes, _windows.CredFree.restype = [ctypes.c_void_p], None


def read() -> Account | None:
    """The saved account, or None when Vans saved none."""
    found = ctypes.POINTER(_Credential)()
    if not _windows.CredReadW(TARGET, GENERIC, 0, ctypes.byref(found)):
        return _nothing_there()
    try:
        entry = found.contents
        secret = ctypes.string_at(entry.CredentialBlob, entry.CredentialBlobSize).decode("utf-16-le")
        return Account(entry.Comment, entry.UserName, secret)
    finally:
        _windows.CredFree(found)


def save(account: Account) -> None:
    secret = account.password.encode("utf-16-le")
    blob = ctypes.create_string_buffer(secret, len(secret))
    entry = _Credential(Type=GENERIC, TargetName=TARGET, Comment=account.base_url, UserName=account.email,
                        CredentialBlobSize=len(secret), CredentialBlob=ctypes.cast(blob, ctypes.c_void_p),
                        Persist=THIS_COMPUTER)
    if not _windows.CredWriteW(ctypes.byref(entry), 0):
        raise ctypes.WinError(ctypes.get_last_error())


def delete() -> None:
    if not _windows.CredDeleteW(TARGET, GENERIC, 0):
        _nothing_there()


def _nothing_there() -> None:
    """The last call found no entry. Another reason is an error."""
    code = ctypes.get_last_error()
    if code != NOT_FOUND:
        raise ctypes.WinError(code)
