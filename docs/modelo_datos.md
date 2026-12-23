# Modelo de datos - Practicas IICG

Diseno de referencia del docente. Si el equipo disena su propio
modelo, reemplaza este archivo antes de usar el agente @modelos.
Las opciones (choices) se definen con models.TextChoices; el codigo
(izquierda) es lo que se guarda y el texto (derecha) lo que se ve.

## App cuentas

### PerfilUsuario
- usuario: OneToOneField(User, related_name="perfil",
  on_delete=CASCADE)
- rut: CharField(12)
- telefono: CharField(20), opcional
- anio_ingreso: PositiveIntegerField, null, blank (solo estudiantes)
- nivel_estudios: CharField(40), opcional (ejemplo: octavo nivel)

## App organizaciones

### Empresa
- nombre: CharField(150)
- rut: CharField(12), unico
- direccion: CharField(200) (direccion y ciudad)
- telefono: CharField(20), opcional
- actividad: CharField(20) con opciones: agropecuaria, pesca,
  mineria, industria, electricidad, construccion, comercio, turismo,
  transporte, ti, financieros, profesionales, inmobiliarias,
  educacion, salud, administracion, otra
- actividad_otra: CharField(100), opcional (cuando actividad = otra)
- trabajadores: CharField(10) con opciones: micro, pequena, mediana,
  grande (Ley 20.416)
- ventas: CharField(10) con las mismas opciones (por ventas anuales)
- naturaleza: CharField(10) con opciones: publica, privada, sin_fines

### Supervisor
- empresa: ForeignKey(Empresa, related_name="supervisores",
  on_delete=CASCADE)
- nombre: CharField(150)
- cargo: CharField(100)
- area: CharField(100), opcional
- correo: EmailField
- telefono: CharField(20), opcional

## App practicas

### ProcesoAcademico
- nombre: CharField(80) (ejemplo: Proceso 2026)
- fecha_limite_postulacion: DateField
- fecha_cierre_registro: DateField
- horas_minimas: PositiveIntegerField, por defecto 420
- dias_habiles_anticipacion: PositiveIntegerField, por defecto 5
- nota_minima: DecimalField(3, 1), por defecto 5.0 (aprobacion del
  supervisor y del informe)
- peso_informe: PositiveIntegerField, por defecto 70
- peso_supervisor: PositiveIntegerField, por defecto 30
- encuesta_desde: DateField (desde esa fecha la encuesta de
  percepcion es obligatoria para formalizar el informe)
- activo: BooleanField, por defecto True

### Practica
- estudiante: ForeignKey(User, related_name="practicas",
  on_delete=PROTECT)
- proceso: ForeignKey(ProcesoAcademico, related_name="practicas",
  on_delete=PROTECT)
- empresa: ForeignKey(organizaciones.Empresa,
  related_name="practicas", on_delete=PROTECT)
- supervisor: ForeignKey(organizaciones.Supervisor,
  related_name="practicas", on_delete=PROTECT)
- docente: ForeignKey(User, related_name="practicas_asignadas",
  null, blank, on_delete=SET_NULL)
- como_consiguio: CharField(10) con opciones: eciem, directa, portal,
  contactos, otro
- como_consiguio_otro: CharField(100), opcional
- modalidad: CharField(10) con opciones: presencial, online, hibrida
- supervision_remota: CharField(200), opcional
- plataforma: CharField(60), opcional
- fecha_inicio: DateField, null, blank
- fecha_termino: DateField, null, blank
- total_horas: PositiveIntegerField, null, blank
- dias_trabajo: CharField(80), opcional
- horario: CharField(120), opcional
- colacion: CharField(60), opcional
- estado: CharField(25) con opciones: borrador, enviada, en_revision,
  con_observaciones, rechazada, cancelada, aprobada, autorizada,
  en_desarrollo, termino_notificado, informe_recibido, en_evaluacion,
  informe_pendiente, reprobada, finalizada. Por defecto: borrador.
- fecha_recepcion: DateField, null, blank (cuando secretaria recibe)
- fecha_limite_revision: DateField, null, blank
- fecha_limite_correccion: DateField, null, blank
- fecha_aviso_termino: DateField, null, blank
- fecha_entrega_informe: DateField, null, blank
- recepcion_formalizada: BooleanField, por defecto False
- encuesta_respondida: BooleanField, por defecto False
- nota_final: DecimalField(3, 1), null, blank
- registrada_en_banner: BooleanField, por defecto False
- creada: DateTimeField, automatica al crear
- Permisos propios (Meta.permissions): recibir_practica,
  resolver_practica, gestionar_cierre, asignar_docente,
  evaluar_informe, gestionar_rubrica, ver_reportes

### Documento
- practica: ForeignKey(Practica, related_name="documentos",
  on_delete=CASCADE)
- tipo: CharField(20) con opciones: formulario, formulario_firmado,
  plan, plan_firmado, carta, carta_firmada, constancia,
  constancia_firmada, informe, anexos
- archivo: FileField(upload_to="practicas/%Y/%m/")
- version: PositiveIntegerField, por defecto 1
- subido_por: ForeignKey(User, related_name="documentos_subidos",
  null, blank, on_delete=SET_NULL)
- fecha: DateTimeField, automatica al crear

### PlanPractica
- practica: OneToOneField(Practica, related_name="plan",
  on_delete=CASCADE)
- objetivo_general: TextField
- software: TextField, opcional
- fecha_inicio: DateField, null, blank
- fecha_termino: DateField, null, blank
- total_horas: PositiveIntegerField, null, blank

### ItemPlan
- plan: ForeignKey(PlanPractica, related_name="items",
  on_delete=CASCADE)
- tipo: CharField(10) con opciones: objetivo, actividad, producto
- codigo: CharField(10) (OE1, 1, P1)
- texto: TextField

### BitacoraSemana
- practica: ForeignKey(Practica, related_name="bitacoras",
  on_delete=CASCADE)
- semana: PositiveIntegerField
- fecha_inicio_semana: DateField
- horas: PositiveIntegerField
- actividades: TextField
- herramientas: TextField, opcional
- dificultades: TextField, opcional
- soluciones: TextField, opcional
- resultados: TextField, opcional
- Restriccion unica (Meta.constraints, UniqueConstraint): practica y
  semana.

### HistorialEtapa
- practica: ForeignKey(Practica, related_name="historial",
  on_delete=CASCADE)
- estado: CharField(25), con las mismas opciones de Practica.estado
- comentario: TextField, opcional
- fecha: DateTimeField, automatica al crear
- usuario: ForeignKey(User, related_name="cambios_practica", null,
  blank, on_delete=SET_NULL)

## App evaluaciones

### Rubrica
- nombre: CharField(200)
- carrera: CharField(150), opcional
- resultados_aprendizaje: TextField, opcional
- archivo: FileField(upload_to="rubricas/")
- exigencia: DecimalField(3, 2), por defecto 0.60
- activa: BooleanField, por defecto False
- creada: DateTimeField, automatica al crear
- creada_por: ForeignKey(User, related_name="rubricas_creadas",
  null, blank, on_delete=SET_NULL)

### SeccionRubrica
- rubrica: ForeignKey(Rubrica, related_name="secciones",
  on_delete=CASCADE)
- orden: PositiveIntegerField
- tipo: CharField(80) (ejemplo: Aspectos de Forma)
- ponderacion: DecimalField(5, 4) (0.05 = 5%)
- Orden por defecto: orden.

### IndicadorRubrica
- seccion: ForeignKey(SeccionRubrica, related_name="indicadores",
  on_delete=CASCADE)
- orden: PositiveIntegerField
- resultado_aprendizaje: CharField(250), opcional
- apartado: CharField(150), opcional
- indicador: TextField
- criterio: TextField, opcional
- descripcion_0: TextField (nivel de 0 puntos)
- descripcion_1: TextField (nivel de 1 punto)
- descripcion_2: TextField (nivel de 2 puntos)
- Orden por defecto: orden. La rubrica del sistema es de tres niveles
  (0, 1 y 2 puntos).

### EvaluacionInforme
- practica: ForeignKey(practicas.Practica,
  related_name="evaluaciones_informe", on_delete=CASCADE)
- rubrica: ForeignKey(Rubrica, related_name="evaluaciones",
  on_delete=PROTECT)
- docente: ForeignKey(User, related_name="evaluaciones_realizadas",
  on_delete=PROTECT)
- numero: PositiveIntegerField, por defecto 1 (1 = primera revision,
  2 = revision tras correcciones)
- estado: CharField(10) con opciones: borrador, enviada. Por
  defecto: borrador.
- observaciones: TextField, opcional
- nota: DecimalField(3, 1), null, blank
- porcentaje: DecimalField(5, 1), null, blank
- enviada_en: DateTimeField, null, blank
- creada: DateTimeField, automatica al crear

### PuntajeIndicador
- evaluacion: ForeignKey(EvaluacionInforme, related_name="puntajes",
  on_delete=CASCADE)
- indicador: ForeignKey(IndicadorRubrica, related_name="puntajes",
  on_delete=PROTECT)
- puntaje: PositiveSmallIntegerField, null, blank (0, 1 o 2)
- comentario: CharField(250), opcional
- Restriccion unica (Meta.constraints, UniqueConstraint): evaluacion
  e indicador.

### EvaluacionSupervisor
Instrumento provisional de competencias genericas: el docente lo
reemplaza cuando tenga el formulario oficial de la empresa.
- practica: OneToOneField(practicas.Practica,
  related_name="evaluacion_supervisor", on_delete=CASCADE)
- token: CharField(36), unico (texto de un uuid4)
- solicitada_en: DateTimeField, automatica al crear
- respondida_en: DateTimeField, null, blank
- horas_confirmadas: BooleanField, por defecto False
- comunicacion, trabajo_equipo, responsabilidad, etica,
  resolucion_problemas, aprendizaje, herramientas,
  orientacion_logro: DecimalField(2, 1), null, blank (cada una de 1.0
  a 7.0)
- comentarios: TextField, opcional
- nota: DecimalField(3, 1), null, blank (promedio de las ocho)

## App notificaciones

### Notificacion
- practica: ForeignKey(practicas.Practica,
  related_name="notificaciones", null, blank, on_delete=SET_NULL)
- destinatario: EmailField
- asunto: CharField(200)
- cuerpo: TextField
- tipo: CharField(30) (ejemplo: postulacion_enviada)
- enviada: BooleanField, por defecto False
- error: CharField(200), opcional
- fecha: DateTimeField, automatica al crear

## App reportes
Sin modelos. Solo vistas (ver docs/reglas_flujo.md). La app inicio
(portada) tampoco tiene modelos y existe siempre.
