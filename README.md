# Practicas IICG - proyecto base de la prueba

Sistema para gestionar las Practicas Pre-Profesionales de Ingenieria en
Informacion y Control de Gestion (UCN, Coquimbo). Django 5 + PostgreSQL
en Docker. Los **modelos, el admin y las migraciones ya estan escritos**;
el unico cambio de configuracion que hacen ellos es pasar la base de
datos de SQLite a PostgreSQL; el resto (pantallas, logica, roles) lo construyen los estudiantes con los
agentes de OpenCode (`.opencode/agents/`).

## Para los estudiantes
Sigue la guia `prueba-practicas-iicg.pdf`. Resumen:

    cp .env.example .env          (Windows: copy .env.example .env)
    # completa POSTGRES_PASSWORD y SECRET_KEY en .env
    # cambia DATABASES de settings.py a PostgreSQL (ver la guia, seccion 2.2)
    docker compose up --build -d
    docker compose exec web python manage.py migrate
    docker compose exec web python manage.py cargar_demo
    docker compose exec web python manage.py createsuperuser

Archivos de prueba en `docs/ejemplos/`.

## Para la docente
1. Sube esta carpeta al repositorio https://github.com/IICG-Coquimbo/Reca232026 (sin `.env`).
2. Con `gh auth login` hecho, ejecuta (crea Milestones Etapa 1 a 4, las
   etiquetas est-nombre-apellido y la plantilla de issues con la lista de
   estudiantes):

       python herramientas/preparar_repositorio.py IICG-Coquimbo/Reca232026 estudiantes.csv

   El CSV necesita la columna `nombre`; una columna `etiqueta` opcional
   reemplaza la regla automatica. Sube luego la plantilla generada
   (`.github/ISSUE_TEMPLATE/caso-de-prueba.yml`).
3. Para evaluar los issues puedes reutilizar el kit de evaluacion de la
   Prueba 2 (mismos Milestones, etiquetas y pesos 2/2/1/2).

## Que esta verificado y que no
- Verificado en un entorno de prueba (con SQLite; el proyecto parte asi): `check` sin errores,
  migraciones aplican y `makemigrations --check` no detecta cambios,
  `cargar_demo` es idempotente, los lectores de Word y Excel de
  `docs/referencia/` leen los archivos de `docs/ejemplos/` y sus datos
  caben en los modelos.
- NO verificado: el codigo que generen los agentes a partir de
  `docs/reglas_flujo.md`, ni el arranque con PostgreSQL y Docker (los
  archivos Docker siguen el patron de la Prueba 2). Haz una corrida de
  prueba completa antes de la fecha de la prueba.
- El instrumento del supervisor (ocho competencias, 1.0 a 7.0) es
  provisional hasta contar con el formulario oficial de la empresa.
