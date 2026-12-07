from datetime import timedelta
from django.conf import settings
from django.contrib.auth import authenticate, login, logout
from django.shortcuts import redirect, render
from django.utils import timezone
from rest_framework import status, viewsets
from rest_framework.permissions import AllowAny, IsAuthenticated
from rest_framework.response import Response
from rest_framework.views import APIView
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import AccessToken, RefreshToken

from .decorators import sesion_requerida_html
from .models import SesionUsuario, Tarea
from .serializers import TareaSerializer


def _obtener_ip(request):
    x_forwarded_for = request.META.get("HTTP_X_FORWARDED_FOR")
    if x_forwarded_for:
        return x_forwarded_for.split(",")[0].strip()
    return request.META.get("REMOTE_ADDR")


def _validar_sesion_jwt_activa(request):
    """
    Si la petición viene con Bearer JWT, verifica que su jti siga activo y no expirado
    en la tabla SesionUsuario de MySQL.
    """
    auth_header = request.META.get("HTTP_AUTHORIZATION", "")
    if not auth_header.startswith("Bearer "):
        return True, None

    raw_token = auth_header.split(" ", 1)[1].strip()
    if not raw_token:
        return False, Response(
            {"error": "Token de acceso ausente o mal formado.", "codigo": "token_ausente"},
            status=status.HTTP_401_UNAUTHORIZED,
        )

    try:
        token = AccessToken(raw_token)
    except TokenError as exc:
        mensaje = str(exc).lower()
        codigo = "token_vencido" if "expired" in mensaje else "token_invalido"
        detalle = (
            "El Access Token ha expirado. Renuévalo usando tu Refresh Token."
            if codigo == "token_vencido"
            else "El Access Token es inválido o está mal formado."
        )
        return False, Response(
            {"error": detalle, "codigo": codigo},
            status=status.HTTP_401_UNAUTHORIZED,
        )

    jti = token.get("jti")
    user_id = token.get("user_id")
    sesion = SesionUsuario.objects.filter(
        jti_access=jti,
        usuario_id=user_id,
    ).first()

    if not sesion or not sesion.esta_vigente():
        return False, Response(
            {
                "error": "La sesión asociada a este token fue cerrada, revocada o expiró.",
                "codigo": "sesion_invalida",
            },
            status=status.HTTP_401_UNAUTHORIZED,
        )

    return True, None


class LoginJWTView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        username = (request.data.get("username") or "").strip()
        password = request.data.get("password") or ""

        if not username or not password:
            return Response(
                {
                    "error": "Debes ingresar 'username' y 'password'.",
                    "codigo": "credenciales_incompletas",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        user = authenticate(request, username=username, password=password)
        if user is None:
            return Response(
                {
                    "error": "Credenciales inválidas.",
                    "codigo": "credenciales_invalidas",
                },
                status=status.HTTP_401_UNAUTHORIZED,
            )

        if not user.is_active:
            return Response(
                {
                    "error": "La cuenta de usuario está inactiva.",
                    "codigo": "usuario_inactivo",
                },
                status=status.HTTP_403_FORBIDDEN,
            )

        refresh = RefreshToken.for_user(user)
        access = refresh.access_token

        ahora = timezone.now()
        refresh_lifetime = settings.SIMPLE_JWT.get(
            "REFRESH_TOKEN_LIFETIME", timedelta(days=7)
        )
        expira_en = ahora + refresh_lifetime

        # Sesión persistente en Django (se mantiene tras cerrar pestaña/navegador)
        login(request, user)
        request.session.set_expiry(int(refresh_lifetime.total_seconds()))
        request.session.save()

        sesion = SesionUsuario.objects.create(
            usuario=user,
            session_key=request.session.session_key,
            jti_access=str(access["jti"]),
            jti_refresh=str(refresh["jti"]),
            user_agent=(request.META.get("HTTP_USER_AGENT") or "")[:255],
            ip_address=_obtener_ip(request),
            activa=True,
            expira_en=expira_en,
        )
        request.session["sesion_usuario_id"] = sesion.id
        request.session.save()

        return Response(
            {
                "mensaje": "Inicio de sesión exitoso.",
                "sesion_id": sesion.id,
                "expira_en": expira_en.isoformat(),
                "access": str(access),
                "refresh": str(refresh),
                "usuario": {
                    "id": user.id,
                    "username": user.username,
                    "email": user.email,
                },
            },
            status=status.HTTP_200_OK,
        )


class RefreshJWTView(APIView):
    permission_classes = [AllowAny]

    def post(self, request):
        raw_refresh = (request.data.get("refresh") or "").strip()
        if not raw_refresh:
            return Response(
                {
                    "error": "El campo 'refresh' es obligatorio para renovar el Access Token.",
                    "codigo": "refresh_ausente",
                },
                status=status.HTTP_400_BAD_REQUEST,
            )

        try:
            refresh_token = RefreshToken(raw_refresh)
        except TokenError as exc:
            mensaje = str(exc).lower()
            codigo = "refresh_vencido" if "expired" in mensaje else "refresh_invalido"
            detalle = (
                "El Refresh Token ha expirado. Debes iniciar sesión nuevamente."
                if codigo == "refresh_vencido"
                else "El Refresh Token es inválido o está revocado."
            )
            return Response(
                {"error": detalle, "codigo": codigo},
                status=status.HTTP_401_UNAUTHORIZED,
            )

        jti_refresh_actual = str(refresh_token.get("jti"))
        user_id = refresh_token.get("user_id")
        ahora = timezone.now()

        sesion = SesionUsuario.objects.filter(
            jti_refresh=jti_refresh_actual,
            usuario_id=user_id,
        ).first()

        if sesion and not sesion.esta_vigente():
            return Response(
                {
                    "error": "La sesión fue cerrada o revocada. Inicia sesión nuevamente.",
                    "codigo": "sesion_revocada",
                },
                status=status.HTTP_401_UNAUTHORIZED,
            )

        # Rotación del Refresh Token si está habilitada en SIMPLE_JWT
        rotar = settings.SIMPLE_JWT.get("ROTATE_REFRESH_TOKENS", False)
        blacklist_after = settings.SIMPLE_JWT.get("BLACKLIST_AFTER_ROTATION", False)

        nuevo_refresh_str = raw_refresh
        nuevo_jti_refresh = jti_refresh_actual

        if rotar:
            if blacklist_after:
                try:
                    refresh_token.blacklist()
                except Exception:
                    pass
            refresh_token.set_jti()
            refresh_token.set_exp()
            nuevo_refresh_str = str(refresh_token)
            nuevo_jti_refresh = str(refresh_token["jti"])

        nuevo_access = refresh_token.access_token
        nuevo_jti_access = str(nuevo_access["jti"])

        refresh_lifetime = settings.SIMPLE_JWT.get(
            "REFRESH_TOKEN_LIFETIME", timedelta(days=7)
        )
        nueva_expiracion = ahora + refresh_lifetime

        if sesion:
            sesion.jti_access = nuevo_jti_access
            sesion.jti_refresh = nuevo_jti_refresh
            sesion.expira_en = nueva_expiracion
            sesion.save(update_fields=["jti_access", "jti_refresh", "expira_en"])

        return Response(
            {
                "mensaje": "Token renovado correctamente.",
                "access": str(nuevo_access),
                "refresh": nuevo_refresh_str,
                "expira_en": nueva_expiracion.isoformat(),
            },
            status=status.HTTP_200_OK,
        )


class LogoutRevocarSesionView(APIView):
    permission_classes = [IsAuthenticated]

    def post(self, request):
        raw_refresh = (request.data.get("refresh") or "").strip()
        if raw_refresh:
            try:
                token_obj = RefreshToken(raw_refresh)
                if settings.SIMPLE_JWT.get("BLACKLIST_AFTER_ROTATION", False):
                    try:
                        token_obj.blacklist()
                    except Exception:
                        pass
                jti_ref = str(token_obj.get("jti"))
                SesionUsuario.objects.filter(
                    usuario=request.user, jti_refresh=jti_ref
                ).update(activa=False, revocada_en=timezone.now())
            except TokenError:
                pass

        # Revocar sesión asociada al Access Token actual o a la sesión del usuario
        auth_header = request.META.get("HTTP_AUTHORIZATION", "")
        if auth_header.startswith("Bearer "):
            try:
                acc = AccessToken(auth_header.split(" ", 1)[1].strip())
                SesionUsuario.objects.filter(
                    usuario=request.user, jti_access=str(acc.get("jti"))
                ).update(activa=False, revocada_en=timezone.now())
            except TokenError:
                pass

        sesion_id = request.session.get("sesion_usuario_id")
        if sesion_id:
            SesionUsuario.objects.filter(id=sesion_id, usuario=request.user).update(
                activa=False, revocada_en=timezone.now()
            )

        logout(request)
        request.session.flush()

        return Response(
            {"mensaje": "Sesión cerrada y tokens revocados correctamente."},
            status=status.HTTP_200_OK,
        )


class SesionesUsuarioListView(APIView):
    permission_classes = [IsAuthenticated]

    def get(self, request):
        sesiones = SesionUsuario.objects.filter(usuario=request.user)
        data = [
            {
                "id": s.id,
                "activa": s.activa,
                "vigente": s.esta_vigente(),
                "creada_en": s.creada_en.isoformat(),
                "expira_en": s.expira_en.isoformat(),
                "revocada_en": s.revocada_en.isoformat() if s.revocada_en else None,
                "ip_address": s.ip_address,
                "user_agent": s.user_agent,
            }
            for s in sesiones
        ]
        return Response({"sesiones": data}, status=status.HTTP_200_OK)


class TareaViewSet(viewsets.ModelViewSet):
    """
    API REST completa para incidencias/tareas (GET lista y por ID, POST, PUT, DELETE).
    """

    queryset = Tarea.objects.all().order_by("-id")
    serializer_class = TareaSerializer
    permission_classes = [IsAuthenticated]

    def initial(self, request, *args, **kwargs):
        super().initial(request, *args, **kwargs)
        valida, respuesta_error = _validar_sesion_jwt_activa(request)
        if not valida:
            self.permission_denied(request, message=respuesta_error.data.get("error"))


@sesion_requerida_html
def inicio(request):
    return render(request, "inicio.html")


@sesion_requerida_html
def crear_tarea(request):
    return render(request, "crear.html")


@sesion_requerida_html
def detalle_tarea(request, id):
    return render(request, "detalle.html", {"id": id})


@sesion_requerida_html
def editar_tarea(request, id):
    return render(request, "editar.html", {"id": id})


@sesion_requerida_html
def eliminar_tarea(request, id):
    return render(request, "eliminar.html", {"id": id})


def login_pagina(request):
    if request.user.is_authenticated:
        return redirect("inicio")
    return render(request, "login.html")