from functools import wraps
from django.contrib.auth import logout
from django.shortcuts import redirect
from django.urls import reverse
from django.utils import timezone
from rest_framework_simplejwt.exceptions import TokenError
from rest_framework_simplejwt.tokens import AccessToken

from .models import SesionUsuario


def sesion_requerida_html(vista_func):
    """
    Decorador personalizado con functools.wraps para proteger vistas HTML.
    Verifica que exista sesión válida en Django/MySQL o token JWT vigente
    registrado y activo en SesionUsuario. Si no es válida, redirige a /login/.
    """

    @wraps(vista_func)
    def _wrapped_view(request, *args, **kwargs):
        ahora = timezone.now()

        # 1. Revisar si hay sesión de usuario autenticada en Django
        if request.user.is_authenticated:
            sesion_id = request.session.get("sesion_usuario_id")
            if sesion_id:
                sesion = SesionUsuario.objects.filter(
                    id=sesion_id,
                    usuario=request.user,
                    activa=True,
                    expira_en__gt=ahora,
                ).first()
                if sesion:
                    request.sesion_activa = sesion
                    return vista_func(request, *args, **kwargs)
                logout(request)
                request.session.flush()
                return redirect(f"{reverse('login')}?motivo=sesion_revocada")

            # Si está autenticado por sesión estándar de Django y no expiró
            if request.session.session_key:
                return vista_func(request, *args, **kwargs)

        # 2. Revisar si envía Bearer Access Token en Authorization header
        auth_header = request.META.get("HTTP_AUTHORIZATION", "")
        if auth_header.startswith("Bearer "):
            raw_token = auth_header.split(" ", 1)[1].strip()
            try:
                token = AccessToken(raw_token)
                jti = token.get("jti")
                user_id = token.get("user_id")
                sesion = (
                    SesionUsuario.objects.select_related("usuario")
                    .filter(
                        jti_access=jti,
                        usuario_id=user_id,
                        activa=True,
                        expira_en__gt=ahora,
                    )
                    .first()
                )
                if sesion and sesion.usuario.is_active:
                    request.user = sesion.usuario
                    request.sesion_activa = sesion
                    return vista_func(request, *args, **kwargs)
            except TokenError:
                pass

        return redirect(f"{reverse('login')}?motivo=no_autenticado")

    return _wrapped_view