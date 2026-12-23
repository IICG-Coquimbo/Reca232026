# Compila todos los templates del proyecto y falla, con el nombre del
# archivo, si alguno tiene un error de sintaxis. No lo ejecutes con
# python directo: usa el comando de AGENTS.md (dentro de Docker).
import glob

from django.template.loader import get_template

for ruta in glob.glob("**/templates/**/*.html", recursive=True):
    get_template(ruta.split("templates/", 1)[1])
print("templates OK")
