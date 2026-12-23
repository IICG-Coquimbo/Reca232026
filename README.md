# Practicas IICG - proyecto base de la prueba

Sistema para gestionar las Practicas Pre-Profesionales de Ingenieria en
Informacion y Control de Gestion (UCN, Coquimbo). Django 5 + PostgreSQL
en Docker. Los **modelos, el admin y las migraciones ya estan escritos**;
el unico cambio de configuracion que hacen ellos es pasar la base de
datos de SQLite a PostgreSQL; el resto (pantallas, logica, roles) lo construyen los estudiantes con los
agentes de OpenCode (`.opencode/agents/`).

## Ruta
Sigue la guia `prueba-practicas-iicg.pdf`. Resumen:

    cp .env.example .env          (Windows: copy .env.example .env)
    # completa POSTGRES_PASSWORD y SECRET_KEY en .env
    # cambia DATABASES de settings.py a PostgreSQL (ver la guia, seccion 2.2)
    docker compose up --build -d
    docker compose exec web python manage.py migrate
    docker compose exec web python manage.py cargar_demo
    docker compose exec web python manage.py createsuperuser

Archivos de prueba en `docs/ejemplos/`.


