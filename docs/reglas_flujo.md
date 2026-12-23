# Reglas de flujo (logica de Practicas IICG)

## Donde vive la logica
- En apps/practicas/servicios.py, apps/evaluaciones/servicios.py y
  apps/notificaciones/servicios.py, como funciones normales (no son
  vistas). Las vistas las llaman desde form_valid y no repiten la
  logica.
- Cada funcion que toca varias tablas usa transaction.atomic().
- Si una regla no se cumple, la funcion lanza ValidationError con un
  mensaje en espanol; la vista lo muestra en el formulario.
- La hora de hoy es timezone.localdate(). Dias habiles = lunes a
  viernes (no se consideran feriados).

## Modulos de referencia (se copian, NO se reescriben)
Leer Word y Excel es delicado; el docente entrega modulos ya
probados. Copialos tal cual:
- docs/referencia/lectores.py  ->  apps/practicas/lectores.py
  (leer_formulario, leer_plan, coinciden_fechas)
- docs/referencia/importador_rubrica.py ->
  apps/evaluaciones/importador.py  (leer_rubrica, calcular_nota)
Requieren python-docx y openpyxl en requirements.txt. Las funciones
de servicios los llaman; no cambies su contenido.

## Estados de la practica y etapas
Las 7 etapas: 1 Preparacion, 2 Documentacion, 3 Revision,
4 Desarrollo, 5 Termino, 6 Informe, 7 Cierre. Diccionario
ETAPA_DE_ESTADO en apps/practicas/servicios.py:
borrador y enviada -> 2; en_revision, con_observaciones, rechazada,
cancelada, aprobada y autorizada -> 3; en_desarrollo -> 4;
termino_notificado -> 5; informe_recibido, en_evaluacion,
informe_pendiente y reprobada -> 6; finalizada -> 7.

Transiciones permitidas (diccionario TRANSICIONES; cualquier otra es
un error):
borrador -> enviada
enviada -> en_revision
en_revision -> aprobada | con_observaciones | rechazada
con_observaciones -> enviada (reenvio) | cancelada (plazo vencido)
aprobada -> autorizada
autorizada -> en_desarrollo
en_desarrollo -> termino_notificado
termino_notificado -> informe_recibido
informe_recibido -> en_evaluacion | reprobada
en_evaluacion -> informe_pendiente | finalizada | reprobada
informe_pendiente -> en_evaluacion (reenvio) | reprobada (vencido)
- Todo cambio de estado pasa por registrar_estado, que crea una fila
  de HistorialEtapa (RNF-03).

## Funciones de apps/notificaciones/servicios.py
- notificar(destinatarios, asunto, cuerpo, tipo, practica=None):
  para cada correo crea una Notificacion y envia el correo con
  django.core.mail.send_mail (remitente DEFAULT_FROM_EMAIL). Si el
  envio falla guarda enviada=False y el error, y NO interrumpe el
  flujo. (RF-26, RNF-05)
- correos_con_permiso(codigo): correos de los usuarios activos que
  tienen ese permiso (por grupo), sin repetir.

## Funciones de apps/practicas/servicios.py
- dias_habiles_despues(fecha, n): fecha que resulta de sumar n dias
  habiles.
- registrar_estado(practica, nuevo_estado, usuario=None,
  comentario=""): valida con TRANSICIONES, cambia el estado y crea el
  HistorialEtapa. (RNF-03)
- adjuntar_documento(practica, tipo, archivo, usuario): valida por
  tipo y tamano (maximo 10 MB): formulario y plan solo .docx; los
  demas tipos solo PDF (extension .pdf y el archivo empieza con
  %PDF-), salvo anexos (.pdf o .zip). Crea el Documento con version =
  cantidad de documentos del mismo tipo + 1. (RNF-01)
- importar_formulario(usuario, archivo): exige el permiso
  practicas.add_practica (el superusuario lo tiene). Usa
  leer_formulario. Si faltan la empresa o el supervisor lanza
  ValidationError. Con empresa (get_or_create por rut) y supervisor
  (get_or_create por empresa y correo) crea la Practica en estado
  borrador con el proceso activo, o actualiza el borrador existente
  del estudiante; completa el PerfilUsuario si esta vacio; guarda el
  archivo con adjuntar_documento (tipo formulario) y devuelve
  (practica, avisos). No exige que todo este completo: el estudiante
  corrige en la pantalla siguiente. (RF-03, RNF-07)
- importar_plan(practica, archivo, usuario): exige estado borrador o
  con_observaciones. Usa leer_plan; reemplaza el PlanPractica y sus
  ItemPlan (tipo objetivo, actividad, producto); guarda fechas y
  horas del plan; adjunta el archivo (tipo plan); devuelve los avisos
  de leer_plan mas los de coinciden_fechas contra la practica. (RF-04)
- enviar_postulacion(practica, usuario): exige estado borrador o
  con_observaciones y que la practica sea del usuario. Exige:
  (1) hoy menor o igual a proceso.fecha_limite_postulacion; si el
  estado es con_observaciones, ademas hoy menor o igual a
  fecha_limite_correccion; (2) fecha_inicio mayor o igual a
  dias_habiles_despues(hoy, proceso.dias_habiles_anticipacion);
  (3) fecha_termino posterior a fecha_inicio y total_horas mayor o
  igual a proceso.horas_minimas; (4) plan con objetivo_general, al
  menos 3 items de tipo objetivo, al menos 1 actividad y 1 producto;
  (5) fechas y horas de la practica iguales a las del plan;
  (6) un Documento formulario_firmado y otro plan_firmado. Si todo
  se cumple: fecha_recepcion = hoy, estado enviada, correo al
  estudiante y a quienes tienen recibir_practica. (RF-05, RF-06,
  RF-10)
- recibir_practica(practica, usuario): enviada -> en_revision;
  fecha_limite_revision = dias_habiles_despues(hoy, 5); correo al
  estudiante. (RF-08)
- resolver_practica(practica, decision, comentario, usuario): decision
  es aprobada, con_observaciones o rechazada. Exige estado
  en_revision. Observaciones exige comentario; guarda
  fecha_limite_correccion = dias_habiles_despues(hoy, 10). Correo al
  estudiante con el comentario. (RF-09, RF-10)
- enviar_carta(practica, archivo, usuario): exige estado aprobada;
  adjunta tipo carta; correo al estudiante. (RF-11)
- subir_carta_firmada(practica, archivo, usuario): exige estado
  aprobada y que exista la carta; adjunta tipo carta_firmada. (RF-12)
- autorizar_inicio(practica, usuario): exige estado aprobada, un
  Documento carta_firmada cuya fecha sea menor o igual a
  fecha_inicio, y hoy menor o igual a fecha_inicio. aprobada ->
  autorizada; correo al estudiante. (RF-12)
- guardar_bitacora(practica, datos, usuario): exige estado autorizada
  o en_desarrollo, fecha_inicio menor o igual a hoy, semana mayor que
  0 y horas entre 1 y 60. Si el estado es autorizada pasa a
  en_desarrollo. Crea o actualiza la semana. (RF-13)
- notificar_termino(practica, usuario): exige en_desarrollo y hoy
  mayor o igual a fecha_termino. La suma de horas de la bitacora debe
  ser mayor o igual a proceso.horas_minimas. Si hoy es mayor que
  fecha_termino + 10 dias corridos se acepta, pero el comentario del
  historial dice "Notificado fuera de plazo". Guarda
  fecha_aviso_termino = hoy, estado termino_notificado, correo a
  secretaria y al estudiante. (RF-14)
- enviar_constancia(practica, archivo, usuario): exige
  termino_notificado; adjunta tipo constancia; correo al estudiante.
  El estudiante sube la firmada con adjuntar_documento (tipo
  constancia_firmada). (RF-15)
- registrar_encuesta(practica, usuario): encuesta_respondida = True.
  (RF-15)
- entregar_informe(practica, archivo, usuario, anexos=None): exige
  estado termino_notificado o informe_pendiente.
  * Primera entrega (termino_notificado): hoy menor o igual a
    fecha_termino + 30 dias corridos. Adjunta tipo informe (y anexos
    si vienen), fecha_entrega_informe = hoy, estado informe_recibido.
  * Correccion (informe_pendiente): hoy menor o igual a
    fecha_limite_correccion. Adjunta una nueva version, estado
    en_evaluacion y crea una nueva EvaluacionInforme (numero 2) para
    el mismo docente y rubrica, en borrador. Correo al docente.
  (RF-18, RF-23)
- formalizar_recepcion(practica, usuario): exige informe_recibido.
  Si hoy es mayor o igual a proceso.encuesta_desde exige
  encuesta_respondida. recepcion_formalizada = True y llama a
  revisar_habilitacion. (RF-19)
- revisar_habilitacion(practica): si recepcion_formalizada y existe
  EvaluacionSupervisor respondida: si su nota es menor que
  proceso.nota_minima, la practica queda reprobada (correos al
  estudiante y a jefatura); si no, queda "habilitada para evaluacion"
  (aparece en el listado de Informes de jefatura). Si el supervisor
  aun no responde, no hace nada: el informe espera. Tambien la llama
  responder_evaluacion_supervisor. (RF-19)
- asignar_docente(practica, docente, usuario): exige estado
  informe_recibido, recepcion_formalizada, supervisor respondido con
  nota mayor o igual a la minima, una Rubrica activa y que el docente
  tenga evaluar_informe. Guarda el docente, crea la EvaluacionInforme
  (numero 1, borrador) con un PuntajeIndicador vacio por cada
  IndicadorRubrica, estado en_evaluacion, correos al docente y al
  estudiante. (RF-21)
- procesar_plazos(hoy=None): (1) con_observaciones con
  fecha_limite_correccion anterior a hoy -> cancelada; (2)
  informe_pendiente con fecha_limite_correccion anterior a hoy ->
  reprobada; (3) recordatorio por correo si faltan 2 dias o menos
  para el plazo de una correccion, si pasaron 8 o mas dias corridos
  desde fecha_termino sin notificar el termino, o si faltan 5 dias o
  menos para los 30 dias de entrega del informe. Devuelve un dict con
  las cantidades canceladas y recordadas. (RF-27)
- registrar_banner(practica, usuario): exige finalizada;
  registrada_en_banner = True. (RF-24)
- resumen_por_etapa(): cantidad de practicas por etapa y estado.
  plazos_por_vencer(dias=3): practicas con una fecha limite de
  correccion o de revision dentro de esos dias. carga_docentes():
  evaluaciones en borrador por docente. promedio_notas(): promedio de
  nota_final de las finalizadas. (RF-25)

## Funciones de apps/evaluaciones/servicios.py
- importar_rubrica(archivo, usuario): solo .xlsx de hasta 10 MB. Usa
  leer_rubrica; si devuelve None o la rubrica no tiene los tres
  niveles 0, 1 y 2, lanza ValidationError con los avisos. Crea
  Rubrica, SeccionRubrica e IndicadorRubrica (descripcion_0, _1 y _2)
  y devuelve (rubrica, avisos). Queda inactiva. (RF-20)
- activar_rubrica(rubrica, usuario): la deja activa y desactiva las
  demas. (RF-20)
- estructura_rubrica(rubrica): arma el diccionario que espera
  calcular_nota (niveles y secciones con sus indicadores en orden).
- guardar_puntajes(evaluacion, puntajes, observaciones, usuario):
  puntajes es un diccionario {id de indicador: 0, 1, 2 o vacio}.
  Exige evaluacion en borrador y del docente. (RF-22)
- enviar_evaluacion(evaluacion, usuario): exige que todos los
  indicadores tengan puntaje. Calcula con calcular_nota (exigencia de
  la rubrica) y guarda nota, porcentaje, enviada_en y estado enviada.
  * Nota mayor o igual a proceso.nota_minima: llama a cerrar_practica.
  * Menor y numero 1: la practica pasa a informe_pendiente con
    fecha_limite_correccion = hoy + 10 dias corridos; correo al
    estudiante con las observaciones.
  * Menor y numero 2: la practica queda reprobada; correos.
  (RF-22, RF-23, RNF-08)
- cerrar_practica(practica): nota_final = nota informe x peso_informe
  / 100 + nota supervisor x peso_supervisor / 100, con un decimal.
  Estado finalizada; correo al estudiante con el desglose de ambas
  evaluaciones y a secretaria. (RF-24)
- solicitar_evaluacion_supervisor(practica, usuario): exige estado
  termino_notificado o posterior y que no exista una solicitud.
  Crea la EvaluacionSupervisor con token = str(uuid4()) y envia al
  supervisor un correo con el enlace SITE_URL + /supervisor/<token>/
  (SITE_URL se lee de la variable de entorno, por defecto
  http://localhost:8000). (RF-16, RNF-06)
- responder_evaluacion_supervisor(token, datos): exige que el token
  exista y que no se haya respondido. Cada competencia entre 1.0 y
  7.0; nota = promedio con un decimal; guarda respondida_en; correo a
  secretaria; llama a revisar_habilitacion. Un enlace ya usado se
  rechaza. (RF-17, RNF-06)

## Decisiones del docente sobre requerimientos ambiguos
- Las 7 etapas y sus plazos vienen del recurso "Tu practica paso a
  paso" de la carrera. La plataforma institucional futura no se
  modela.
- RF-03 y RF-04: el sistema lee el Word (.docx), no el PDF. El PDF
  firmado se guarda como respaldo y es obligatorio (RF-05). Si un dato
  no se puede leer, se avisa y el estudiante lo completa a mano.
- RF-11, RF-15 y RF-24: carta, constancia y encuesta se manejan como
  archivos y marcas; no se generan documentos automaticamente.
- RF-17: el instrumento del supervisor es provisional (8
  competencias de 1.0 a 7.0) hasta contar con el formulario oficial.
- RF-20: la rubrica es de tres niveles (0, 1 y 2 puntos). Una rubrica
  con otro formato se rechaza con un mensaje claro.
- RF-24: la nota minima de aprobacion (5.0) es la misma para el
  informe y para el supervisor y se lee de ProcesoAcademico.
- RF-27: no hay tareas automaticas; secretaria presiona "Procesar
  plazos".
- RF-26: en desarrollo el correo se imprime en la consola del
  contenedor (EMAIL_BACKEND de consola).
- RF-25: los reportes usan consultas con agregaciones; no hay
  graficos obligatorios.
- RNF-02: los datos de la practica se filtran por rol en el queryset
  de cada vista.

## Quien ve que practica (filtro del queryset en las vistas)
- El superusuario se trata como Administrador: ve todo y puede
  hacer todas las acciones (asi se prueba antes de crear los roles).
- Estudiante: solo las suyas.
- Secretaria y Jefatura: todas menos borrador.
- Docente: las que tiene asignadas.
- Administrador: todas.
- El RUT y el telefono del estudiante se muestran solo a quien tiene
  recibir_practica, resolver_practica o asignar_docente, al docente
  asignado y al administrador. (RNF-02)

## Archivos y correo (decisiones tecnicas)
- Los formularios con archivos usan enctype="multipart/form-data" y
  los archivos se guardan con MEDIA_ROOT (carpeta media/ del proyecto).
  Las descargas pasan por una vista que revisa el permiso; no se
  sirve media/ publicamente fuera de DEBUG.
- Correo: EMAIL_BACKEND de consola por defecto; con variables de
  entorno (EMAIL_HOST, EMAIL_PORT, EMAIL_HOST_USER,
  EMAIL_HOST_PASSWORD) usa SMTP. (RNF-05)

## Acciones y URLs
Las acciones son FormView con template accion_form.html. Formato:
URL, nombre, formulario, permiso, funcion.
- /registro/  registro (CreateView, sin login)  cuentas:registro
- /practica/  practica_detail (estado, barra de 7 etapas, documentos,
  historial; si no tiene practica ofrece empezar)  practicas.add_practica
- /practica/importar-formulario/  formulario_importar
  ImportarWordForm (archivo)  practicas.add_practica
  importar_formulario; luego redirige a practica_editar
- /practica/<id>/editar/  practica_editar (UpdateView: modalidad,
  fechas, horas, horario, supervision_remota, plataforma,
  como_consiguio; muestra los avisos de la lectura)
  practicas.change_practica (solo propias, solo en borrador o
  con_observaciones)
- /practica/<id>/empresa/  empresa_editar  UpdateView de Empresa y de
  Supervisor de la practica  practicas.change_practica
- /practica/<id>/importar-plan/  plan_importar  ImportarWordForm
  practicas.change_practica  importar_plan
- /practica/<id>/documento/  documento_subir  SubirPdfForm (tipo:
  formulario_firmado o plan_firmado o carta_firmada o
  constancia_firmada, archivo)  practicas.change_practica
  adjuntar_documento
- /practica/<id>/enviar/  postulacion_enviar  ConfirmarForm (sin
  campos)  practicas.change_practica  enviar_postulacion
- /documentos/<id>/  documento_descargar (revisa permiso por rol)
- /bitacora/  bitacora_list  /bitacora/nueva/, /bitacora/<id>/editar/
  bitacora_create, bitacora_update (BitacoraForm)
  practicas.add_practica  guardar_bitacora
- /practica/<id>/termino/  termino_notificar  ConfirmarForm
  practicas.change_practica  notificar_termino
- /practica/<id>/informe/  informe_entregar  InformeForm (archivo PDF,
  anexos opcional)  practicas.change_practica  entregar_informe
- /postulaciones/  postulacion_list (filtrada por rol; filtro por
  estado)  practicas.recibir_practica o practicas.resolver_practica
- /postulaciones/<id>/  postulacion_detail (datos, plan, documentos,
  historial)  mismo permiso
- /postulaciones/<id>/recibir/  postulacion_recibir  ConfirmarForm
  practicas.recibir_practica  recibir_practica
- /postulaciones/<id>/resolver/  postulacion_resolver  ResolverForm
  (decision: RadioSelect; comentario)  practicas.resolver_practica
  resolver_practica
- /postulaciones/<id>/carta/  carta_enviar  SubirPdfForm (archivo)
  practicas.recibir_practica  enviar_carta
- /postulaciones/<id>/autorizar/  inicio_autorizar  ConfirmarForm
  practicas.recibir_practica  autorizar_inicio
- /cierre/  cierre_list (practicas desde termino_notificado)
  practicas.gestionar_cierre
- /cierre/<id>/constancia/  constancia_enviar  SubirPdfForm
  practicas.gestionar_cierre  enviar_constancia
- /cierre/<id>/encuesta/  encuesta_registrar  ConfirmarForm
  practicas.gestionar_cierre  registrar_encuesta
- /cierre/<id>/solicitar-supervisor/  supervisor_solicitar
  ConfirmarForm  practicas.gestionar_cierre
  solicitar_evaluacion_supervisor
- /cierre/<id>/formalizar/  recepcion_formalizar  ConfirmarForm
  practicas.gestionar_cierre  formalizar_recepcion
- /cierre/<id>/banner/  banner_registrar  ConfirmarForm
  practicas.gestionar_cierre  registrar_banner
- /cierre/plazos/  plazos_procesar  ConfirmarForm
  practicas.gestionar_cierre  procesar_plazos (muestra el resumen)
- /supervisor/<token>/  supervisor_evaluar  EvaluacionSupervisorForm
  (sin login; las 8 competencias, horas_confirmadas, comentarios)
  responder_evaluacion_supervisor
- /rubricas/  rubrica_list  practicas.gestionar_rubrica
- /rubricas/subir/  rubrica_subir  SubirRubricaForm (archivo .xlsx)
  practicas.gestionar_rubrica  importar_rubrica
- /rubricas/<id>/  rubrica_detail (secciones, indicadores y niveles)
- /rubricas/<id>/activar/  rubrica_activar  ConfirmarForm
  practicas.gestionar_rubrica  activar_rubrica
- /informes/  informe_list (practicas habilitadas o en evaluacion)
  practicas.asignar_docente
- /informes/<id>/asignar/  docente_asignar  AsignarDocenteForm
  (docente: Select con los usuarios activos que tienen el
  permiso practicas.evaluar_informe, por grupo, por permiso directo o
  porque son superusuarios)
  practicas.asignar_docente  asignar_docente
- /evaluaciones/  evaluacion_list (las del docente)
  practicas.evaluar_informe
- /evaluaciones/<id>/  evaluacion_form  EvaluacionInformeForm (un
  RadioSelect 0/1/2 por indicador, agrupado por seccion, mas
  observaciones; botones "Guardar borrador" y "Enviar evaluacion")
  practicas.evaluar_informe  guardar_puntajes y enviar_evaluacion.
  Muestra la nota calculada una vez enviada.
- /reportes/  reporte_panel  practicas.ver_reportes
- /notificaciones/  notificacion_list  notificaciones.view_notificacion
