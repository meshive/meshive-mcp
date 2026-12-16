"""References to values saved in a workspace, for the value of an environment variable: "{{secret:NAME}}" and
"{{hf_token:ID}}". A reference names a saved value; it isn't the value, so it is shown where a secret value is hidden.

The rule is the SDK's `meshive.is_secret_ref`; an SDK from before it reads references with the same rule here.
"""
from __future__ import annotations

import re

try:
    from meshive import is_secret_ref as _sdk_is_secret_ref
except ImportError:  # meshive < 1.14
    _sdk_is_secret_ref = None

_SECRET_REF = re.compile(r"^\{\{\s*secret\s*:\s*[A-Za-z_][A-Za-z0-9_]{0,127}\s*\}\}$")
_HF_TOKEN_REF = re.compile(r"^\{\{\s*hf_token\s*:\s*[1-9][0-9]{0,9}\s*\}\}$")


def is_secret_ref(value: object) -> bool:
    """Whether a value is a whole reference to a saved value (surrounding whitespace ignored)."""
    if _sdk_is_secret_ref is not None:
        return bool(_sdk_is_secret_ref(value))
    if not isinstance(value, str):
        return False
    text = value.strip()
    return bool(_SECRET_REF.match(text) or _HF_TOKEN_REF.match(text))
