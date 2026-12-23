# Identidad del sistema - Practicas IICG

## Nombre y pie de pagina
- Nombre del sistema: Practicas IICG
- Pie de pagina, texto de la izquierda: Practicas IICG - Ingenieria en
  Informacion y Control de Gestion

## Colores
- --color-primario: #1F4E79   (azul institucional: menu, botones)
- --color-secundario: #12304D (azul oscuro: pie de pagina)
- --color-acento: #E8A33D     (ambar: avisos y plazos)
- --color-fondo: #F4F7FA      (fondo de la pagina)
- --color-texto: #1F2933      (texto)

## Logo
- static/img/logo.svg (un birrete y un documento). Lo reemplaza cada
  equipo.

## Opciones del menu (izquierda)
Inicio | Mi practica | Bitacora | Postulaciones | Cierre | Rubricas |
Informes | Mis evaluaciones | Reportes | Notificaciones |
Administracion
- Cada una se muestra con el permiso indicado:
  Mi practica y Bitacora: practicas.add_practica. Postulaciones:
  practicas.recibir_practica o practicas.resolver_practica. Cierre:
  practicas.gestionar_cierre. Rubricas: practicas.gestionar_rubrica.
  Informes: practicas.asignar_docente. Mis evaluaciones:
  practicas.evaluar_informe. Reportes: practicas.ver_reportes.
  Notificaciones: notificaciones.view_notificacion.
  Administracion: usuario staff.

## Etapas de la practica
- La pantalla "Mi practica" muestra una barra con las 7 etapas
  (Preparacion, Documentacion, Revision, Desarrollo, Termino,
  Informe, Cierre) y destaca la etapa actual. Cada etapa muestra el
  plazo que corresponde (por ejemplo, "te quedan 6 dias habiles para
  corregir") con el color de acento cuando faltan 3 dias o menos.

## Formato de numeros y fechas
- Fechas: dd-mm-aaaa ({{ valor|date:"d-m-Y" }}).
- Notas con un decimal y coma: {{ valor|floatformat:"1" }}.
