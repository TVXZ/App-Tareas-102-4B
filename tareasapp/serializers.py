from rest_framework import serializers
from .models import Tarea


class TareaSerializer(serializers.ModelSerializer):
    class Meta:
        model = Tarea
        fields = ["id", "titulo", "descripcion", "completada", "creada_en", "actualizada_en"]
        read_only_fields = ["id", "creada_en", "actualizada_en"]

    def validate_titulo(self, value):
        titulo_limpio = (value or "").strip()
        if not titulo_limpio:
            raise serializers.ValidationError("El título es obligatorio y no puede estar vacío.")
        if len(titulo_limpio) < 3:
            raise serializers.ValidationError("El título debe tener al menos 3 caracteres.")
        return titulo_limpio

    def validate_descripcion(self, value):
        descripcion_limpia = (value or "").strip()
        if not descripcion_limpia:
            raise serializers.ValidationError("La descripción es obligatoria.")
        return descripcion_limpia