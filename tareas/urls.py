from django.contrib import admin
from django.urls import include, path
from drf_spectacular.views import SpectacularAPIView, SpectacularSwaggerView
from rest_framework.routers import DefaultRouter

from tareasapp.views import (
    LoginJWTView,
    LogoutRevocarSesionView,
    RefreshJWTView,
    SesionesUsuarioListView,
    TareaViewSet,
    crear_tarea,
    detalle_tarea,
    editar_tarea,
    eliminar_tarea,
    inicio,
    login_pagina,
)

router = DefaultRouter()
router.register(r"tareas", TareaViewSet, basename="tarea")

urlpatterns = [
    path("admin/", admin.site.urls),
    # Vistas HTML protegidas con decorador personalizado
    path("", inicio, name="index"),
    path("inicio/", inicio, name="inicio"),
    path("login/", login_pagina, name="login"),
    path("crear/", crear_tarea, name="crear"),
    path("detalle/<int:id>/", detalle_tarea, name="detalle"),
    path("editar/<int:id>/", editar_tarea, name="editar"),
    path("eliminar/<int:id>/", eliminar_tarea, name="eliminar"),
    # Autenticación JWT y administración de sesiones
    path("api/auth/login/", LoginJWTView.as_view(), name="jwt_login"),
    path("api/auth/refresh/", RefreshJWTView.as_view(), name="jwt_refresh"),
    path("api/auth/logout/", LogoutRevocarSesionView.as_view(), name="jwt_logout"),
    path("api/auth/sesiones/", SesionesUsuarioListView.as_view(), name="jwt_sesiones"),
    # API REST CRUD (GET, POST, PUT, DELETE)
    path("api/v1/", include(router.urls)),
    # Documentación Swagger / OpenAPI
    path("api/schema/", SpectacularAPIView.as_view(), name="schema"),
    path(
        "api/docs/",
        SpectacularSwaggerView.as_view(url_name="schema"),
        name="swagger-ui",
    ),
]