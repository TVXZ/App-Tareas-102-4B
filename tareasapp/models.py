from django.conf import settings
from django.core.exceptions import ValidationError
from django.db import models
from django.utils import timezone


class Tarea(models.Model):
    titulo = models.CharField(max_length=100)
    descripcion = models.TextField()
    completada = models.BooleanField(default=False)
    creada_en = models.DateTimeField(default=timezone.now)
    actualizada_en = models.DateTimeField(auto_now=True)

    def clean(self):
        errores = {}
        titulo_limpio = (self.titulo or "").strip()
        descripcion_limpia = (self.descripcion or "").strip()

        if not titulo_limpio:
            errores["titulo"] = "El título es obligatorio y no puede estar vacío."
        elif len(titulo_limpio) < 3:
            errores["titulo"] = "El título debe tener al menos 3 caracteres."

        if not descripcion_limpia:
            errores["descripcion"] = "La descripción es obligatoria."

        if errores:
            raise ValidationError(errores)

    def save(self, *args, **kwargs):
        if self.titulo is not None:
            self.titulo = self.titulo.strip()
        if self.descripcion is not None:
            self.descripcion = self.descripcion.strip()
        self.full_clean()
        super().save(*args, **kwargs)

    def __str__(self):
        return f"{self.titulo} ({'Completada' if self.completada else 'Pendiente'})"


class SesionUsuario(models.Model):
    usuario = models.ForeignKey(
        settings.AUTH_USER_MODEL,
        on_delete=models.CASCADE,
        related_name="sesiones_jwt",
    )
    session_key = models.CharField(max_length=120, blank=True, null=True)
    jti_access = models.CharField(max_length=100, unique=True)
    jti_refresh = models.CharField(max_length=100, unique=True)
    user_agent = models.CharField(max_length=255, blank=True, default="")
    ip_address = models.GenericIPAddressField(blank=True, null=True)
    activa = models.BooleanField(default=True)
    creada_en = models.DateTimeField(auto_now_add=True)
    expira_en = models.DateTimeField()
    revocada_en = models.DateTimeField(blank=True, null=True)

    class Meta:
        ordering = ["-creada_en"]

    def revocar(self):
        self.activa = False
        self.revocada_en = timezone.now()
        self.save(update_fields=["activa", "revocada_en"])

    def esta_vigente(self):
        return self.activa and timezone.now() < self.expira_en

    def __str__(self):
        estado = "Activa" if self.esta_vigente() else "Inactiva/Revocada"
        return f"{self.usuario.username} - {estado} ({self.jti_access[:8]}...)"