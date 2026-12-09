# Historial de versiones y cambios — SIGA EMSE

Gestión de configuración (Ingeniería de Software, Unidad III, clase 4).
Numeración `MAYOR.MENOR.PARCHE`: el primer número cambia cuando cambian reglas de operación, el segundo cuando se
agrega una función y el tercero cuando se corrige un defecto puntual.

> Historial reconstruido a partir de las evidencias (`evidencias/`) y de las migraciones (`core/migrations/`).
> Los respaldos de cada versión quedaron fuera del entregable, en `../_fuera_del_entregable/`.

## Versiones

| Versión | Qué cambió | Evidencia |
|---|---|---|
| **v2.3** | Cambios pedidos por el equipo: en Equipos, «Tipo» y «Estado» del mismo alto que «Buscar» (todas las listas desplegables) y nuevo «Ordenar por» (código, nombre, fecha de registro, lectura, próxima mantención, año); en Avisos se quitó «Marcar todos como leídos» (un aviso queda leído al abrirlo) y se agregó marcar como importante con la pestaña «Importantes»; al registrar un equipo, marca, modelo (según la marca), año (desde 1980) y combustible (Bencina, Diésel, Eléctrico) son listas, y la patente chilena se revisa según el año (AB1234 hasta 2007, BCDF12 desde 2007). Al pinchar un contrato se abre su ficha completa (equipos de hoy, personas, historial de asignaciones y OT con costo; Editar y Desactivar pasan a la ficha). La hoja de vida de cada equipo agrega «Dónde estuvo» (contratos por los que pasó, con fechas) y el contrato de cada mantención; se corrigió la fecha vacía de las mantenciones. Cuadros de resumen de la flota (total, disponibles, asignados hoy, en mantención, detenidos, bloqueados) en Equipos y en los paneles de Administrador y Mantenimiento, filtrables por tipo de equipo; cada cuadro lleva a la lista filtrada. **Avisos entre usuarios:** cualquier rol escribe un aviso («Nuevo aviso») a una persona, a una faena (contrato) o a un rol; el Operador solo a su faena, a personas de su faena o de apoyo y a los roles de apoyo. La página Avisos se separa en Para mí / Mi faena / Mi rol / Sistema / Enviados (con quién lo leyó) y muestra De y Para. Un reporte de entrega con falla avisa a Mantenimiento y también a la faena del equipo (sin falla no avisa a nadie). Al elegir el equipo en el reporte se ve su estado (Disponible, En mantención...). Migraciones 0008 y 0009. | `PruebasCambiosV23` (14 pruebas) `PruebasFichaContratoYUbicaciones` (7), `PruebasResumenFlota` (5) y `PruebasAvisosEntreUsuarios` (8); 242 pruebas OK |
| **v2.2.1** | Corrección de las observaciones de la segunda revisión del equipo: los nombres, la patente, el n° de contrato, el usuario y los textos se filtran mientras se escribe (antes solo los números y el RUT) y la pantalla explica qué se quitó; los filtros usan el evento `input`, así funcionan en Android y al pegar texto; los campos numéricos muestran teclado numérico y no aceptan «e», «-» ni «.»; al pegar «9.500» queda 9500 y al pegar «9,5» queda 9 con aviso (km, horas y pesos son enteros); el usuario del inicio de sesión no se modifica; las filas nuevas de repuestos reciben los mismos filtros; se quitó un texto de ayuda de fotos que contradecía al otro; en los datos de ejemplo el responsable de OT-0002 pasa a Mantenimiento; README y CHANGELOG vuelven a la entrega; evidencias actualizadas. | `PruebasRevisionCompaneroV221` (3 pruebas); `evidencias/pruebas_v2.2.1.txt` (208 pruebas OK), `evidencias/cobertura.txt` (96 %), `evidencias/navegador_v2.2.1.txt` (34 casos en Chromium), `evidencias/check_deploy.txt` |
| **v2.2** | Revisión de entradas: validación de textos, números, fechas y archivos en todos los formularios; Bodega ya no modifica los datos de la OT; responsable de OT solo de Mantenimiento; el administrador no se quita su rol; bloqueo de inicio de sesión por usuario + IP; el admin técnico de Django queda de solo consulta para los datos de la operación; filtros en pantalla para números y RUT; fotos solo JPG/PNG/WEBP, máximo 5 MB y 10.000 px, y máximo 5 por OT y por reporte; comentarios línea por línea y comentarios «¿POR QUÉ ASÍ?» con cada decisión de diseño. | `evidencias/revision_entradas_v2.2.txt` (379 casos, 104 corregidos); `PruebasRevisionEntradasV22` (24 pruebas) y `PruebasFotosV22` (4 pruebas); 205 pruebas OK, cobertura 96 % |
| **v2.1** | Interfaz renovada (menú por rol, botones de 44 px, íconos + texto en los estados) y ajustes de roles. Comentarios de documentación por capa y patrón en el código. | Respaldos `_respaldo_antes_interfaz`, `_respaldo_antes_roles`; 177 pruebas OK, cobertura 96 %. Incluye la corrección de redirección abierta en la búsqueda y el Observer de lecturas (CR-002) |
| **v2.0** | Avance EMSE: documentos de equipos con revisión HSEQ y vencimientos, contratos, asignaciones sin solape (también en la base de datos), hora de corte del reporte de entrega, tareas programadas. | Migraciones 0005 a 0007; respaldo `_respaldo_antes_avance_26-11.zip` |
| **v1.1** | Corrige los 22 defectos encontrados en la v1.0 y optimiza consultas (panel principal de p95 7,8 s a 1,3 s). | `evidencias/pruebas_v1.1.txt`, `evidencias/carga_v1.1.json`, `evidencias/concurrencia.json` |
| **v1.0** | Primera versión del prototipo según el Informe 2. | `evidencias/pruebas_sobre_v1.0.txt` (22 de 56 pruebas fallan), `evidencias/carga_v1.0.json`, `evidencias/concurrencia_antes.json` |

## Defectos encontrados en la v1.0 y corregidos en la v1.1 (resumen)

| Severidad | Defecto | Prueba que lo detectó en la v1.0 |
|---|---|---|
| Crítica | Fotos entregadas sin sesión o sin permiso | PR17c, PR17d, PR17e |
| Crítica | Bodega podía cerrar una OT | PR08f |
| Crítica | El operador veía el listado de OT | PR14g |
| Alta | Una petición GET creaba una OT preventiva; un POST podía crear más de una | PR04f, PR04g |
| Alta | El mismo reporte enviado dos veces se guardaba dos veces | PR03b |
| Alta | Una falla reportada no creaba la OT correctiva enlazada | PR05c |
| Media | Costo pendiente informado como ahorro; hoja de vida sin advertir costo incompleto | PR05b, PR05d |
| Media | Fecha de término anterior al inicio aceptada | PR08b, PR08h |
| Media | Imagen de más de 5 MB aceptada | PR17b |

Detalle completo de los 22 casos (11 fallos y 11 errores) en `evidencias/pruebas_sobre_v1.0.txt`.
Además, la prueba de concurrencia mostró que 10 clics simultáneos en "Crear OT preventiva" creaban 10 OT
(`evidencias/concurrencia_antes.json`); en la v1.1 queda 1 (`evidencias/concurrencia.json`).

Severidad según la clase 3: **Crítica** (seguridad o integridad de datos), **Alta** (impide una función),
**Media** (afecta parcialmente), **Baja** (detalle visual).

## Defectos encontrados en la revisión de entradas (v2.1) y corregidos en la v2.2

Origen: revisión manual de un integrante del equipo + un script que envió 379 entradas inválidas a todos los
formularios y páginas (`evidencias/revision_entradas_v2.2.txt`). Cada defecto tiene su prueba en `PruebasRevisionEntradasV22`.

| Severidad | Defecto | Prueba |
|---|---|---|
| Crítica | Con costo estimado $0 la OT se cerraba sin pedir aprobación (se saltaba la regla del 15 %) | `test_costos_maximo_y_estimado_minimo` |
| Crítica | El administrador podía bajar la lectura actual al editar un equipo (se saltaba la regla del reporte) | `test_editar_equipo_no_baja_la_lectura` |
| Crítica | El admin técnico de Django (/admin/) permitía cerrar OT, cambiar lecturas o aprobar documentos sin reglas | `test_admin_tecnico_no_salta_reglas` |
| Alta | Bodega podía cambiar estado, responsable y fechas de una OT | `test_bodega_no_cambia_datos_de_la_ot` |
| Alta | El responsable de una OT podía ser un operador o bodega | `test_responsable_solo_mantenimiento` |
| Alta | El administrador podía quitarse su propio rol (y dejar el sistema sin administrador) | `test_admin_no_se_quita_su_rol` |
| Alta | Cualquiera podía bloquear la cuenta de otra persona con 5 claves malas | `test_bloqueo_no_afecta_a_otra_ip` |
| Alta | Lecturas de 99.999.999 km y saltos enormes en un reporte sin justificación | `test_reporte_lectura_maxima_y_salto` |
| Alta | Intervalo de mantención 0 y última mantención mayor que la lectura actual | `test_intervalo_y_aviso_mayores_que_cero`, `test_ultima_mantencion_no_supera_lectura_actual` |
| Media | Manual del equipo: se aceptaba cualquier archivo llamado .pdf | `test_manual_debe_ser_pdf` |
| Media | Documentos: se aceptaban GIF, audio WAV y video AVI; documentos vencidos o emitidos en el futuro | `test_tipos_de_archivo_del_documento`, `test_fechas_de_documento` |
| Media | Cantidad de repuestos como texto libre ("abc", "-3"); costos de $99 mil millones | `test_cantidad_de_item`, `test_costos_maximo_y_estimado_minimo` |
| Media | Fechas de OT del año 1900 o 2999; término en el futuro | `test_fechas_de_ot` |
| Media | Un contrato con asignaciones vigentes se podía desactivar | `test_no_desactiva_contrato_con_asignaciones_vigentes` |
| Baja | Nombres, apellidos, marca, faena, proveedor, etc. aceptaban "@@@" o "Juan123"; año 0 o 3000 | `test_nombre_y_apellido_solo_letras`, `test_textos_del_equipo_exigen_letras`, `test_anio_del_equipo` |
| Baja | Consulta de flota mostraba contratos desactivados | `test_consulta_flota_sin_contratos_desactivados` |
| Media | Fotos: se aceptaban GIF, BMP o TIFF, imágenes de medidas absurdas y cantidades ilimitadas por OT o reporte | `PruebasFotosV22` |
| Baja | (v2.2.1) Nombres, patente y textos dejaban escribir caracteres no permitidos; el filtro de números no funcionaba en Android; dos ayudas de fotos se contradecían; un dato de ejemplo tenía a Bodega como responsable | `PruebasRevisionCompaneroV221`, `evidencias/navegador_v2.2.1.txt` |
| Baja | Buscador vacío mostraba «No se encontró ningún equipo para «»» | `test_buscador_vacio` |
| Baja | Campos numéricos y RUT dejaban escribir letras o signos (el error aparecía recién al enviar) | Filtro en pantalla (`app.js`); el servidor ya los rechazaba |

## Solicitudes de cambio

Proceso: registrar → analizar impacto → decidir → ejecutar → verificar → cerrar.

| ID | Cambio | Motivo | Impacto | Decisión y verificación |
|---|---|---|---|---|
| CR-001 | React + Node.js + PostgreSQL (informe) → Django + SQLite (prototipo) | El equipo domina Django; plazo corto; un solo framework reduce el riesgo; EMSE no tiene área TI | Cambia la tecnología, no la arquitectura: cliente-servidor, capas, reglas en el servidor y API se mantienen. PostgreSQL sigue disponible cambiando `DATABASES` | Aprobado. Verificado con la suite completa y `PruebasRN09Rendimiento` |
| CR-002 | Aviso de umbral: primero como llamada directa desde la vista; después, implementado como Observer (señal `lectura_registrada` en `core/signals.py`), como proponía el informe | Alinear el código con el diseño (patrón Observer) y desacoplar la vista del aviso | La vista solo anuncia la lectura; el receptor decide si avisa. La tarea programada cada 15 min sigue como respaldo | Implementado el 1 de diciembre. Verificado con `PruebasObserverLecturas` (3 pruebas) y `PruebasRQ23Correos` |
| CR-004 | Validación de entradas (v2.2) | Revisión del equipo detectó datos absurdos aceptados y roles con más permisos de los necesarios | Solo se agregan validaciones y restricciones; no cambia la base de datos (sin migraciones) | Aprobado el 2 de diciembre. Verificado con 28 pruebas nuevas y la suite completa (205 OK) |
| CR-003 | Cola de sincronización sin conexión → borrador local + envío único (`uuid_envio`) | Alcance del prototipo | Sin pérdidas ni duplicados al reintentar; la sincronización automática queda para una versión futura | Postergado. Verificado el no-duplicado con `PruebasRQ17ReporteEntrega` |
