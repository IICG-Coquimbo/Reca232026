# Roles y permisos - Practicas IICG

Permiso = <app>.<accion>_<modelo>. Apps con modelos: cuentas,
organizaciones, practicas, evaluaciones y notificaciones.
Registro publico: si (RF-01). Crea el User (username = correo), su
PerfilUsuario y lo agrega al grupo Estudiante. Los demas roles los
crea el administrador en el admin de Django.
El supervisor de la empresa NO tiene cuenta: responde su evaluacion
con un enlace unico (RF-17, RNF-06).

## Roles (grupos)
- Estudiante: practicas.view_practica (solo las suyas),
  practicas.add_practica, practicas.change_practica (solo las suyas y
  mientras el estado lo permita), practicas.view/add/change_documento
  (solo los suyos), practicas.view/add/change/delete_bitacorasemana
  (solo las suyas), organizaciones.view/add/change_empresa y
  organizaciones.view/add/change_supervisor.
  Menu: Inicio, Mi practica, Bitacora.
- Secretaria: practicas.view_practica, practicas.recibir_practica,
  practicas.gestionar_cierre, practicas.view_documento,
  practicas.add_documento, practicas.view_historialetapa,
  notificaciones.view_notificacion, evaluaciones.view_rubrica,
  evaluaciones.view_evaluacionsupervisor.
  Menu: Inicio, Postulaciones, Cierre, Notificaciones.
- Jefatura: practicas.view_practica, practicas.resolver_practica,
  practicas.asignar_docente, practicas.ver_reportes,
  practicas.view_documento, practicas.gestionar_rubrica,
  evaluaciones.view/add_rubrica, evaluaciones.view_evaluacioninforme.
  Menu: Inicio, Postulaciones, Rubricas, Informes, Reportes.
- Docente: practicas.view_practica (solo las asignadas),
  practicas.evaluar_informe, practicas.view_documento (solo las de
  sus practicas), evaluaciones.view_rubrica,
  evaluaciones.view/change_evaluacioninforme (solo las suyas),
  evaluaciones.view/change_puntajeindicador.
  Menu: Inicio, Mis evaluaciones.
- Administrador: TODOS los permisos de cuentas, organizaciones,
  practicas, evaluaciones y notificaciones, y marcado como "Es staff".
  Menu: Inicio, Postulaciones, Administracion.

## Permiso por accion
- Importar formulario y plan, adjuntar firmados, enviar postulacion,
  corregir, subir carta firmada, bitacora, notificar termino y
  entregar informe: practicas.add_practica o practicas.change_practica
  y la practica debe ser del usuario.
- Recibir postulacion, adjuntar carta, autorizar inicio: 
  practicas.recibir_practica
- Aprobar, observar o rechazar: practicas.resolver_practica
- Constancia, encuesta, solicitar evaluacion del supervisor,
  formalizar recepcion del informe, registrar en Banner, procesar
  plazos: practicas.gestionar_cierre
- Asignar docente: practicas.asignar_docente
- Subir y activar rubricas: practicas.gestionar_rubrica
- Evaluar informe (guardar y enviar): practicas.evaluar_informe y la
  evaluacion debe ser del docente
- Panel de reportes: practicas.ver_reportes
- Empresas, supervisores, procesos academicos y notificaciones: admin
  de Django (Es staff).

## Usuarios de demostracion (clave "clave1234")
- admin1: Administrador
- secretaria1: Secretaria
- jefatura1: Jefatura
- docente1 y docente2: Docente
- estudiante1: Estudiante, con su PerfilUsuario (RUT 12.345.678-9)
Los correos de los usuarios de demostracion son <usuario>@ucn.cl.

## Datos de demostracion
- ProcesoAcademico "Proceso 2026": limite de postulacion 15-01-2027,
  cierre de registro 15-01-2027, 420 horas, 5 dias habiles, nota
  minima 5.0, pesos 70 y 30, encuesta desde 01-01-2027, activo.
- No se crean practicas, empresas ni rubricas: se hacen durante las
  pruebas con los archivos de la carpeta docs/ejemplos.
