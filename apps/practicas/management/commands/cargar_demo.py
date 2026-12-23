"""Carga datos de demostracion: proceso academico, empresas y supervisores.

Se puede ejecutar varias veces: no duplica nada.
    docker compose exec web python manage.py cargar_demo
"""
from datetime import date

from django.core.management.base import BaseCommand

from apps.organizaciones.models import Empresa, Supervisor
from apps.practicas.models import ProcesoAcademico

EMPRESAS = [
    {"rut": "76.111.222-3", "nombre": "Agricola Valle S.A.", "direccion": "Av. Costanera 123, Coquimbo",
     "telefono": "+56 51 222 3333", "actividad": "ti", "trabajadores": "mediana",
     "ventas": "mediana", "naturaleza": "privada"},
    {"rut": "77.333.444-5", "nombre": "Soluciones TI del Norte SpA", "direccion": "Los Carrera 450, La Serena",
     "telefono": "+56 51 244 5566", "actividad": "ti", "trabajadores": "pequena",
     "ventas": "pequena", "naturaleza": "privada"},
    {"rut": "61.555.666-7", "nombre": "Municipalidad de Coquimbo", "direccion": "Alcalde Pedro Pablo Muñoz 1, Coquimbo",
     "telefono": "+56 51 220 0000", "actividad": "administracion", "trabajadores": "grande",
     "ventas": "grande", "naturaleza": "publica"},
    {"rut": "65.777.888-9", "nombre": "Fundacion Educar Norte", "direccion": "Av. del Mar 900, La Serena",
     "telefono": "", "actividad": "educacion", "trabajadores": "micro",
     "ventas": "micro", "naturaleza": "sin_fines"},
]

SUPERVISORES = [
    ("76.111.222-3", "Carlos Rojas Diaz", "Jefe de TI", "Tecnologia e Innovacion", "carlos.rojas@valle.cl", "+56 9 5555 6666"),
    ("77.333.444-5", "Paula Vega Mora", "Gerente de Proyectos", "Desarrollo", "paula.vega@solucionesnorte.cl", ""),
    ("61.555.666-7", "Jorge Salinas Pinto", "Director de Control de Gestion", "Control de Gestion", "jsalinas@municoquimbo.cl", ""),
    ("65.777.888-9", "Marcela Tapia Lopez", "Coordinadora Administrativa", "Administracion", "marcela.tapia@educarnorte.cl", ""),
    ("77.333.444-5", "Ignacio Fuentes Rios", "Analista Senior", "Datos", "ignacio.fuentes@solucionesnorte.cl", ""),
]


class Command(BaseCommand):
    help = "Carga el proceso academico, empresas y supervisores de demostracion."

    def handle(self, *args, **opciones):
        proceso, creado = ProcesoAcademico.objects.get_or_create(
            nombre="Proceso 2026",
            defaults=dict(fecha_limite_postulacion=date(2027, 1, 15), fecha_cierre_registro=date(2027, 1, 15),
                          encuesta_desde=date(2027, 1, 1)),
        )
        self.stdout.write(f"Proceso: {proceso} ({'creado' if creado else 'ya existia'})")
        empresas = {}
        for datos in EMPRESAS:
            rut = datos.pop("rut")
            empresa, creada = Empresa.objects.get_or_create(rut=rut, defaults=datos)
            datos["rut"] = rut
            empresas[rut] = empresa
            self.stdout.write(f"Empresa: {empresa} ({'creada' if creada else 'ya existia'})")
        for rut, nombre, cargo, area, correo, telefono in SUPERVISORES:
            sup, creado = Supervisor.objects.get_or_create(
                empresa=empresas[rut], correo=correo,
                defaults=dict(nombre=nombre, cargo=cargo, area=area, telefono=telefono))
            self.stdout.write(f"Supervisor: {sup} ({'creado' if creado else 'ya existia'})")
