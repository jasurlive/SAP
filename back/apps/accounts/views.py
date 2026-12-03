from django.conf import settings
from django.contrib.auth import get_user_model
from django.contrib.auth.models import update_last_login
from django.db.models import Q
from rest_framework import mixins, viewsets
from rest_framework.decorators import api_view, authentication_classes, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle

from .permissions import IsAdminRole
from .serializers import ChangePasswordSerializer, LoginSerializer, UserSerializer
from .tokens import make_token

User = get_user_model()


class LoginThrottle(SimpleRateThrottle):
    scope = "login"  # rate from settings (THROTTLE_LOGIN), per IP: slows down password guessing

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


def session_payload(user):
    return {"token": make_token(user), "expires_in": settings.TOKEN_MAX_AGE, "user": UserSerializer(user).data}


@api_view(["POST"])
@authentication_classes([])
@permission_classes([AllowAny])
@throttle_classes([LoginThrottle])
def login(request):
    serializer = LoginSerializer(data=request.data, context={"request": request})
    serializer.is_valid(raise_exception=True)
    user = serializer.validated_data["user"]
    update_last_login(None, user)
    return Response(session_payload(user))


@api_view(["GET"])
def me(request):
    return Response(UserSerializer(request.user).data)


@api_view(["POST"])
@throttle_classes([LoginThrottle])
def change_password(request):
    serializer = ChangePasswordSerializer(data=request.data, context={"user": request.user})
    serializer.is_valid(raise_exception=True)
    user = serializer.save()
    return Response(session_payload(user))  # the old token is dead now; this device gets a new one


# no DELETE: deactivate instead, so the audit trail keeps pointing at real people
class UserViewSet(mixins.ListModelMixin, mixins.RetrieveModelMixin, mixins.CreateModelMixin,
                  mixins.UpdateModelMixin, viewsets.GenericViewSet):
    serializer_class = UserSerializer
    permission_classes = [IsAdminRole]

    def get_queryset(self):
        qs = User.objects.all().order_by("username")
        if q := self.request.query_params.get("search", "").strip():
            qs = qs.filter(Q(username__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q) | Q(email__icontains=q))
        if role := self.request.query_params.get("role"):
            qs = qs.filter(role=role)
        return qs


@api_view(["GET"])
def people(request):
    """Everyone signed in may pick a person for a "Person" field: id and name only (no emails, no roles).
    ?search= narrows it; ?ids=1,2 resolves stored values, inactive people included."""
    qs = User.objects.order_by("first_name", "username")
    if ids := request.query_params.get("ids"):
        qs = qs.filter(pk__in=[int(i) for i in ids.split(",") if i.isdigit()][:100])
    else:
        qs = qs.filter(is_active=True)
        if q := request.query_params.get("search", "").strip():
            qs = qs.filter(Q(username__icontains=q) | Q(first_name__icontains=q) | Q(last_name__icontains=q))
    return Response([{"id": u.pk, "name": u.display_name, "active": u.is_active} for u in qs[:50]])
