from datetime import date
from decimal import Decimal

from django.contrib.auth.models import Group, Permission, User
from django.core.management.base import BaseCommand, CommandError
from django.db import transaction

from apps.cuentas.models import PerfilUsuario
from apps.practicas.models import ProcesoAcademico

APPS_ADMINISTRADOR = [
    "cuentas",
    "organizaciones",
    "practicas",
    "evaluaciones",
    "notificaciones",
]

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
RUT_ESTUDIANTE_DEMO = "12.345.678-9"


class Command(BaseCommand):
    help = (
        "Crea los grupos y permisos de docs/roles.md. Con --demo crea ademas "
        "los usuarios y datos de demostracion."
    )

    def add_arguments(self, parser):
        parser.add_argument(
            "--demo",
            action="store_true",
            help="Crea los usuarios de prueba, sus perfiles y el proceso academico de demostracion.",
        )

    def handle(self, *args, **opciones):
        with transaction.atomic():
            self._crear_grupos()
            if opciones["demo"]:
                self._crear_demo()

    def _crear_grupos(self):
        permisos = list(Permission.objects.select_related("content_type"))
        por_codigo = {
            f"{permiso.content_type.app_label}.{permiso.codename}": permiso
            for permiso in permisos
        }
        permisos_admin = [
            permiso
            for permiso in permisos
            if permiso.content_type.app_label in APPS_ADMINISTRADOR
        ]

        for nombre in list(PERMISOS_POR_GRUPO) + ["Administrador"]:
            grupo, creado = Group.objects.get_or_create(name=nombre)

            if nombre == "Administrador":
                permisos_grupo = permisos_admin
            else:
                faltantes = [
                    codigo
                    for codigo in PERMISOS_POR_GRUPO[nombre]
                    if codigo not in por_codigo
                ]
                if faltantes:
                    raise CommandError(
                        "No existen los permisos: " + ", ".join(faltantes)
                    )
                permisos_grupo = [
                    por_codigo[codigo] for codigo in PERMISOS_POR_GRUPO[nombre]
                ]

            anteriores = set(grupo.permissions.values_list("pk", flat=True))
            nuevos = {permiso.pk for permiso in permisos_grupo}
            grupo.permissions.set(permisos_grupo)

            if creado:
                estado = "creado"
            elif anteriores != nuevos:
                estado = "actualizado"
            else:
                estado = "sin cambios"

            self.stdout.write(
                f"Grupo {nombre}: {estado} ({len(nuevos)} permisos)"
            )

    def _crear_demo(self):
        for username, nombre_grupo in USUARIOS_DEMO:
            grupo = Group.objects.get(name=nombre_grupo)
            email = f"{username}@ucn.cl"
            usuario, creado = User.objects.get_or_create(
                username=username,
                defaults={"email": email},
            )
            cambios = []

            if usuario.email != email:
                usuario.email = email
                cambios.append("correo")
            if not usuario.is_active:
                usuario.is_active = True
                cambios.append("activo")
            es_staff = nombre_grupo == "Administrador"
            if usuario.is_staff != es_staff:
                usuario.is_staff = es_staff
                cambios.append("staff")
            if not usuario.check_password(CLAVE_DEMO):
                usuario.set_password(CLAVE_DEMO)
                cambios.append("clave")

            grupos_actuales = set(usuario.groups.values_list("pk", flat=True))
            if grupos_actuales != {grupo.pk}:
                usuario.groups.set([grupo])
                cambios.append("grupo")

            if creado or cambios:
                usuario.save()

            if creado:
                self.stdout.write(
                    f"Usuario {username}: creado (grupo {nombre_grupo})"
                )
            elif cambios:
                self.stdout.write(
                    f"Usuario {username}: actualizado ({', '.join(cambios)})"
                )
            else:
                self.stdout.write(f"Usuario {username}: sin cambios")

        estudiante = User.objects.get(username="estudiante1")
        perfil, perfil_creado = PerfilUsuario.objects.get_or_create(
            usuario=estudiante,
            defaults={"rut": RUT_ESTUDIANTE_DEMO},
        )
        if perfil_creado:
            self.stdout.write("Perfil de estudiante1: creado")
        elif perfil.rut != RUT_ESTUDIANTE_DEMO:
            perfil.rut = RUT_ESTUDIANTE_DEMO
            perfil.save(update_fields=["rut"])
            self.stdout.write("Perfil de estudiante1: actualizado")
        else:
            self.stdout.write("Perfil de estudiante1: sin cambios")

        proceso, creado = ProcesoAcademico.objects.get_or_create(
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
        self.stdout.write(
            f"Proceso academico {proceso.nombre}: "
            f"{'creado' if creado else 'sin cambios'}"
        )
