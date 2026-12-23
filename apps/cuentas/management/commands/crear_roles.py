from datetime import date
from decimal import Decimal

from django.contrib.auth.models import Group, Permission, User
from django.core.management.base import BaseCommand
from django.db import transaction

from apps.cuentas.models import PerfilUsuario
from apps.practicas.models import ProcesoAcademico

APPS_ADMIN = ["cuentas", "organizaciones", "practicas", "evaluaciones", "notificaciones"]

ROLES = {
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
    "Administrador": [],
}

USUARIOS_DEMO = [
    ("admin1", "Administrador"),
    ("secretaria1", "Secretaria"),
    ("jefatura1", "Jefatura"),
    ("docente1", "Docente"),
    ("docente2", "Docente"),
    ("estudiante1", "Estudiante"),
]

CLAVE_DEMO = "clave1234"


class Command(BaseCommand):
    help = "Crea los grupos con sus permisos y, con --demo, usuarios y datos de demostracion."

    def add_arguments(self, parser):
        parser.add_argument(
            "--demo",
            action="store_true",
            help="Crea ademas los usuarios y datos de demostracion.",
        )

    def _permiso(self, codigo):
        app_label, codename = codigo.split(".", 1)
        return Permission.objects.get(
            content_type__app_label=app_label, codename=codename
        )

    @transaction.atomic
    def handle(self, *args, **options):
        for nombre, codigos in ROLES.items():
            grupo, creado = Group.objects.get_or_create(name=nombre)
            if nombre == "Administrador":
                permisos = Permission.objects.filter(
                    content_type__app_label__in=APPS_ADMIN
                )
            else:
                permisos = Permission.objects.filter(
                    id__in=[self._permiso(c).id for c in codigos]
                )
            grupo.permissions.set(permisos)
            estado = "creado" if creado else "actualizado"
            self.stdout.write(f"Grupo {nombre}: {estado} ({permisos.count()} permisos)")

        if not options["demo"]:
            self.stdout.write("Sin --demo: no se crean usuarios ni datos de demostracion.")
            return

        for username, rol in USUARIOS_DEMO:
            usuario, creado = User.objects.get_or_create(
                username=username,
                defaults={"email": f"{username}@ucn.cl"},
            )
            cambio = False
            if usuario.email != f"{username}@ucn.cl":
                usuario.email = f"{username}@ucn.cl"
                cambio = True
            if rol == "Administrador" and not usuario.is_staff:
                usuario.is_staff = True
                cambio = True
            if creado:
                usuario.set_password(CLAVE_DEMO)
                cambio = True
            if cambio:
                usuario.save()
            grupo = Group.objects.get(name=rol)
            usuario.groups.add(grupo)
            estado = "creado" if creado else "actualizado"
            self.stdout.write(f"Usuario {username}: {estado} (rol {rol})")

        estudiante = User.objects.get(username="estudiante1")
        perfil, creado = PerfilUsuario.objects.update_or_create(
            usuario=estudiante,
            defaults={"rut": "12.345.678-9"},
        )
        estado = "creado" if creado else "actualizado"
        self.stdout.write(f"Perfil de estudiante1: {estado} (RUT 12.345.678-9)")

        proceso, creado = ProcesoAcademico.objects.update_or_create(
            nombre="Proceso 2026",
            defaults={
                "fecha_limite_postulacion": date(2027, 1, 15),
                "fecha_cierre_registro": date(2027, 1, 15),
                "horas_minimas": 420,
                "dias_habiles_anticipacion": 5,
                "nota_minima": Decimal("5.0"),
                "peso_informe": 70,
                "peso_supervisor": 30,
                "encuesta_desde": date(2027, 1, 1),
                "activo": True,
            },
        )
        estado = "creado" if creado else "actualizado"
        self.stdout.write(f"ProcesoAcademico 'Proceso 2026': {estado}")
