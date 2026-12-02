# DRF calls authenticate() for every request:
#   None -> anonymous, AuthenticationFailed -> 401, (user, token) -> logged in
from rest_framework.authentication import BaseAuthentication, get_authorization_header
from rest_framework.exceptions import AuthenticationFailed

from .tokens import read_token


class BearerTokenAuthentication(BaseAuthentication):
    keyword = "Bearer"

    def authenticate(self, request):
        parts = get_authorization_header(request).decode(errors="ignore").split()
        if not parts or parts[0] != self.keyword:
            return None
        if len(parts) != 2:
            raise AuthenticationFailed("Header must be: Authorization: Bearer <token>")
        user = read_token(parts[1])
        if user is None:
            raise AuthenticationFailed("Your session has expired. Log in again.")
        return user, parts[1]

    def authenticate_header(self, request):
        return self.keyword  # 401 (not 403) when credentials are missing
