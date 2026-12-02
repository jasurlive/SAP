from django.contrib.auth import authenticate, get_user_model
from django.contrib.auth.password_validation import validate_password
from django.core.exceptions import ValidationError as DjangoValidationError
from rest_framework import serializers

User = get_user_model()


def check_password_rules(password, user, field):
    # AUTH_PASSWORD_VALIDATORS from settings: length, too common, numbers only, too close to the username
    try:
        validate_password(password, user)
    except DjangoValidationError as exc:
        raise serializers.ValidationError({field: list(exc.messages)}) from exc


class UserSerializer(serializers.ModelSerializer):
    password = serializers.CharField(write_only=True, required=False, trim_whitespace=False)
    display_name = serializers.CharField(read_only=True)

    class Meta:
        model = User
        fields = [
            "id", "username", "first_name", "last_name", "email", "role", "is_active",
            "display_name", "last_login", "date_joined", "password",
        ]
        read_only_fields = ["last_login", "date_joined"]

    def validate_username(self, value):
        qs = User.objects.filter(username__iexact=value)
        if self.instance:
            qs = qs.exclude(pk=self.instance.pk)
        if qs.exists():
            raise serializers.ValidationError("This username is taken.")
        return value

    def validate(self, data):
        request = self.context.get("request")
        if self.instance is None and not data.get("password"):
            raise serializers.ValidationError({"password": ["Set a password for the new user."]})
        if data.get("password"):
            # unsaved copy with the new values, so "too similar to the username" sees the new username
            keys = ("username", "first_name", "last_name", "email")
            candidate = User(**{k: data.get(k, getattr(self.instance, k, "")) for k in keys})
            check_password_rules(data["password"], candidate, "password")
        # nobody locks themselves out: no self-demotion or self-deactivation
        if self.instance and request and self.instance.pk == request.user.pk:
            if data.get("role", self.instance.role) != self.instance.role:
                raise serializers.ValidationError({"role": ["You can't change your own role."]})
            if data.get("is_active") is False:
                raise serializers.ValidationError({"is_active": ["You can't deactivate yourself."]})
        return data

    def create(self, validated_data):
        password = validated_data.pop("password")
        user = User(**validated_data)
        user.set_password(password)
        user.save()
        return user

    def update(self, instance, validated_data):
        password = validated_data.pop("password", None)
        for key, value in validated_data.items():
            setattr(instance, key, value)
        if password:
            instance.set_password(password)
        instance.save()
        return instance


class LoginSerializer(serializers.Serializer):
    username = serializers.CharField()
    password = serializers.CharField(write_only=True, trim_whitespace=False)

    def validate(self, data):
        user = authenticate(self.context.get("request"), username=data["username"], password=data["password"])
        # one message for "no such user", "wrong password" and "inactive": don't reveal which usernames exist
        if user is None:
            raise serializers.ValidationError("Wrong username or password.")
        data["user"] = user
        return data


class ChangePasswordSerializer(serializers.Serializer):
    old_password = serializers.CharField(trim_whitespace=False)
    new_password = serializers.CharField(trim_whitespace=False)

    def validate_old_password(self, value):
        if not self.context["user"].check_password(value):
            raise serializers.ValidationError("Current password is wrong.")
        return value

    def validate(self, data):
        check_password_rules(data["new_password"], self.context["user"], "new_password")
        return data

    def save(self):
        user = self.context["user"]
        user.set_password(self.validated_data["new_password"])
        user.save(update_fields=["password"])
        return user
