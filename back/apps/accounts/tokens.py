# stateless tokens with django.core.signing (no table): data + timestamp + signature
# a token stops working when it expires (TOKEN_MAX_AGE), the password changes, or the user is deactivated.
# anyone can base64-decode the data part, so it holds only the user id and a password fingerprint.
from django.conf import settings
from django.contrib.auth import get_user_model
from django.core import signing
from django.utils.crypto import salted_hmac

SALT = "apps.accounts.token"


def _password_stamp(user):
    return salted_hmac(SALT, user.password).hexdigest()[:16]


def make_token(user):
    return signing.dumps({"uid": user.pk, "pw": _password_stamp(user)}, salt=SALT, compress=True)


def read_token(token):
    try:
        data = signing.loads(token, salt=SALT, max_age=settings.TOKEN_MAX_AGE)
    except signing.BadSignature:  # also covers SignatureExpired
        return None
    user = get_user_model().objects.filter(pk=data.get("uid"), is_active=True).first()
    if user is None or data.get("pw") != _password_stamp(user):
        return None
    return user
