from django.contrib.auth import authenticate, login, logout
from django.db import IntegrityError
from drf_spectacular.utils import extend_schema
from rest_framework import status
from rest_framework.decorators import api_view, permission_classes, throttle_classes
from rest_framework.permissions import AllowAny
from rest_framework.response import Response
from rest_framework.throttling import SimpleRateThrottle

from .serializers import LoginSerializer, OnboardingSerializer, SignupSerializer, UserSerializer


class SignupThrottle(SimpleRateThrottle):
    """
    Limit account creation per client IP, logged in or not, so the endpoint
    can't be used to mass-create accounts. Rate: REST_FRAMEWORK
    DEFAULT_THROTTLE_RATES["signup"].
    """

    scope = "signup"

    def get_cache_key(self, request, view):
        return self.cache_format % {"scope": self.scope, "ident": self.get_ident(request)}


@extend_schema(request=SignupSerializer, responses={201: UserSerializer})
@api_view(["POST"])
@permission_classes([AllowAny])
@throttle_classes([SignupThrottle])
def signup_view(request):
    """
    Create an account and log in. purdue_verified stays false until email
    verification exists (Engineer A).
    """
    data = SignupSerializer(data=request.data)
    data.is_valid(raise_exception=True)
    try:
        user = data.save()
    except IntegrityError:
        # Two sign-ups with the same email at the same moment.
        return Response({"email": ["An account with this email already exists."]},
                        status=status.HTTP_400_BAD_REQUEST)
    login(request, user, backend="django.contrib.auth.backends.ModelBackend")
    return Response(UserSerializer(user).data, status=status.HTTP_201_CREATED)


@extend_schema(request=LoginSerializer, responses=UserSerializer)
@api_view(["POST"])
@permission_classes([AllowAny])
def login_view(request):
    data = LoginSerializer(data=request.data)
    data.is_valid(raise_exception=True)
    user = authenticate(request, email=data.validated_data["email"].lower(),
                        password=data.validated_data["password"])
    if user is None:
        return Response({"detail": "Email or password is wrong."}, status=status.HTTP_400_BAD_REQUEST)
    login(request, user)
    return Response(UserSerializer(user).data)


@extend_schema(request=None, responses={204: None})
@api_view(["POST"])
def logout_view(request):
    logout(request)
    return Response(status=status.HTTP_204_NO_CONTENT)


@extend_schema(responses=UserSerializer)
@api_view(["GET"])
def me_view(request):
    return Response(UserSerializer(request.user).data)


@extend_schema(request=OnboardingSerializer, responses=UserSerializer)
@api_view(["POST"])
def onboarding_view(request):
    data = OnboardingSerializer(data=request.data)
    data.is_valid(raise_exception=True)
    user = request.user
    for field, value in data.validated_data.items():
        setattr(user, field, value)
    user.onboarding_completed = True
    user.save()
    return Response(UserSerializer(user).data)
