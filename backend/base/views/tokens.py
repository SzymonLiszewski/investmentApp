from contextlib import suppress

from django.conf import settings
from rest_framework.exceptions import PermissionDenied
from rest_framework.response import Response
from rest_framework_simplejwt.exceptions import InvalidToken, TokenError
from rest_framework_simplejwt.tokens import RefreshToken
from rest_framework_simplejwt.views import TokenObtainPairView, TokenRefreshView

COOKIE = "refresh"
PATH = "/api/token/"


class CookieSession:
    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        # Cross-origin scripts must pass a CORS preflight. HTML forms cannot set this header.
        if request.headers.get("X-Requested-With") != "XMLHttpRequest":
            raise PermissionDenied("Missing X-Requested-With header.")

    def issue(self, data):
        response = Response({"access": data["access"]})
        response["Cache-Control"] = "no-store"
        response.set_cookie(
            COOKIE,
            data["refresh"],
            path=PATH,
            httponly=True,
            samesite="Lax",
            secure=settings.REFRESH_COOKIE_SECURE,
            max_age=int(settings.SIMPLE_JWT["REFRESH_TOKEN_LIFETIME"].total_seconds()),
        )
        return response


class LoginView(CookieSession, TokenObtainPairView):
    def post(self, request, *args, **kwargs):
        return self.issue(super().post(request, *args, **kwargs).data)


class RefreshView(CookieSession, TokenRefreshView):
    def post(self, request, *args, **kwargs):
        token = request.COOKIES.get(COOKIE)
        if not token:
            raise InvalidToken("Missing refresh cookie")
        serializer = self.get_serializer(data={"refresh": token})
        try:
            serializer.is_valid(raise_exception=True)
        except TokenError as exc:
            raise InvalidToken(str(exc)) from exc
        return self.issue(serializer.validated_data)


class LogoutView(CookieSession, TokenRefreshView):
    def post(self, request, *args, **kwargs):
        if token := request.COOKIES.get(COOKIE):
            with suppress(TokenError):
                RefreshToken(token).blacklist()
        response = Response(status=204)
        response.delete_cookie(COOKIE, path=PATH, samesite="Lax")
        return response
