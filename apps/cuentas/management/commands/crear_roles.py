"""Crea grupos, permisos y usuarios de demostracion segun docs/roles.md.

Usuarios (clave: clave1234, correo: <usuario>@ucn.cl):
- admin1: Administrador (staff)
- secretaria1: Secretaria
- jefatura1: Jefatura
- docente1 y docente2: Docente
- estudiante1: Estudiante, con PerfilUsuario (RUT 12.345.678-9)
"""

from django.contrib.auth import get_user_model
from django.contrib.auth.models import Group, Permission
from django.contrib.contenttypes.models import ContentType
from django.core.management.base import BaseCommand

from apps.cuentas.models import PerfilUsuario

User = get_user_model()

# Codenames de permiso por grupo (app.codename)
PERMISOS_POR_GRUPO = {
    "Estudiante": [
        "practicas.view_practica",
        "practicas.add_practica",
        "practicas.change_practica",
        "practicas.view_documento",
        "practicas.add_documento",
        "practicas.change_documento",
        "practicas.view_bitacorasemana",
        "practicas.add_bitacorasemana",
        "practicas.change_bitacorasemana",
        "practicas.delete_bitacorasemana",
        "organizaciones.view_empresa",
        "organizaciones.add_empresa",
        "organizaciones.change_empresa",
        "organizaciones.view_supervisor",
        "organizaciones.add_supervisor",
        "organizaciones.change_supervisor",
    ],
    "Secretaria": [
        "practicas.view_practica",
        "practicas.recibir_practica",
        "practicas.gestionar_cierre",
        "practicas.view_documento",
        "practicas.add_documento",
        "practicas.view_historialetapa",
        "notificaciones.view_notificacion",
        "evaluaciones.view_rubrica",
        "evaluaciones.view_evaluacionsupervisor",
    ],
    "Jefatura": [
        "practicas.view_practica",
        "practicas.resolver_practica",
        "practicas.asignar_docente",
        "practicas.ver_reportes",
        "practicas.view_documento",
        "practicas.gestionar_rubrica",
        "evaluaciones.view_rubrica",
        "evaluaciones.add_rubrica",
        "evaluaciones.view_evaluacioninforme",
    ],
    "Docente": [
        "practicas.view_practica",
        "practicas.evaluar_informe",
        "practicas.view_documento",
        "evaluaciones.view_rubrica",
        "evaluaciones.view_evaluacioninforme",
        "evaluaciones.change_evaluacioninforme",
        "evaluaciones.view_puntajeindicador",
        "evaluaciones.change_puntajeindicador",
    ],
    "Administrador": [],  # se le asignan todos los permisos abajo
}

USUARIOS_DEMO = [
    {
        "username": "admin1",
        "email": "admin1@ucn.cl",
        "grupo": "Administrador",
        "staff": True,
        "perfil": None,
    },
    {
        "username": "secretaria1",
        "email": "secretaria1@ucn.cl",
        "grupo": "Secretaria",
        "staff": False,
        "perfil": None,
    },
    {
        "username": "jefatura1",
        "email": "jefatura1@ucn.cl",
        "grupo": "Jefatura",
        "staff": False,
        "perfil": None,
    },
    {
        "username": "docente1",
        "email": "docente1@ucn.cl",
        "grupo": "Docente",
        "staff": False,
        "perfil": None,
    },
    {
        "username": "docente2",
        "email": "docente2@ucn.cl",
        "grupo": "Docente",
        "staff": False,
        "perfil": None,
    },
    {
        "username": "estudiante1",
        "email": "estudiante1@ucn.cl",
        "grupo": "Estudiante",
        "staff": False,
        "perfil": {"rut": "12.345.678-9"},
    },
]

CLAVE_DEMO = "clave1234"


class Command(BaseCommand):
    help = "Crea roles (grupos), permisos y usuarios de demostracion."

    def _obtener_permiso(self, codename_completo):
        app_label, codename = codename_completo.split(".")
        ct = ContentType.objects.get(app_label=app_label, model=codename.split("_")[1])
        return Permission.objects.get(content_type=ct, codename=codename)

    def handle(self, *args, **options):
        # 1. Crear grupos y asignar permisos
        for nombre_grupo, codenames in PERMISOS_POR_GRUPO.items():
            grupo, creado = Group.objects.get_or_create(name=nombre_grupo)
            if creado:
                self.stdout.write(f"Grupo creado: {nombre_grupo}")
            if nombre_grupo == "Administrador":
                # Administrador: TODOS los permisos de las apps del proyecto
                permisos = Permission.objects.filter(
                    content_type__app_label__in=[
                        "cuentas",
                        "organizaciones",
                        "practicas",
                        "evaluaciones",
                        "notificaciones",
                    ]
                )
                grupo.permissions.set(permisos)
                self.stdout.write(
                    f"Administrador: asignados {permisos.count()} permisos (todos)."
                )
            else:
                permisos_validos = []
                for cod in codenames:
                    try:
                        p = self._obtener_permiso(cod)
                        permisos_validos.append(p)
                    except (Permission.DoesNotExist, ContentType.DoesNotExist) as e:
                        self.stdout.write(
                            self.style.WARNING(
                                f"Permiso no encontrado {cod}: {e}"
                            )
                        )
                grupo.permissions.set(permisos_validos)
                self.stdout.write(
                    f"Grupo {nombre_grupo}: {len(permisos_validos)} permisos asignados."
                )

        # 2. Crear usuarios de demostracion
        for datos in USUARIOS_DEMO:
            user, creado = User.objects.get_or_create(
                username=datos["username"],
                defaults={
                    "email": datos["email"],
                    "is_staff": datos["staff"],
                },
            )
            if creado:
                user.set_password(CLAVE_DEMO)
                user.save()
                self.stdout.write(f"Usuario creado: {datos['username']}")
            else:
                # Actualizar datos por si acaso
                user.email = datos["email"]
                user.is_staff = datos["staff"]
                user.set_password(CLAVE_DEMO)
                user.save()
                self.stdout.write(f"Usuario actualizado: {datos['username']}")

            grupo = Group.objects.get(name=datos["grupo"])
            user.groups.clear()
            user.groups.add(grupo)

            # Perfil de estudiante
            if datos["perfil"] is not None:
                PerfilUsuario.objects.get_or_create(
                    usuario=user,
                    defaults={"rut": datos["perfil"]["rut"]},
                )

        self.stdout.write(self.style.SUCCESS("Roles y usuarios demo creados correctamente."))
