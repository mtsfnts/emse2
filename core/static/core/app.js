// SIGA EMSE — comportamiento del lado del navegador
// Capa cliente de la arquitectura cliente-servidor: solo mejora la experiencia (menú móvil, indicador de
// conexión, borrador del reporte en el dispositivo). Ninguna regla de negocio vive aquí: el servidor valida todo.
// CR-003: el borrador local + uuid_envio evitan perder o duplicar reportes; la cola de sincronización
// automática queda para una versión futura.
// ¿POR QUÉ ASÍ? JavaScript simple (sin React/Vue): las páginas las arma el servidor y aquí solo se agregan ayudas
// (menú, borrador sin conexión, avisos). Carga rápido en celulares de faena y no exige compilar nada.
// ¿POR QUÉ ASÍ? Todo el código va dentro de una función que se ejecuta sola (IIFE): así sus variables no quedan
// como globales y no chocan con otras de la página.
// Alternativa descartada: módulos ES (import/export); exigirían más archivos y configuración para un solo script.
(function () {
  // ¿POR QUÉ ASÍ? En pantallas chicas el menú se oculta y se abre con ☰: deja todo el ancho para el contenido. Se
  // cierra con Esc o tocando el fondo, como cualquier menú de celular, para que no haya que aprender nada nuevo.
  // Menú lateral en celular
  const toggle = document.querySelector(".menu-toggle");
  const sidebar = document.querySelector(".sidebar");  // Menú lateral
  const velo = document.querySelector(".velo");  // Fondo oscuro detrás del menú en el celular
  // Abre o cierra el menú
  function menu(abrir) {
    sidebar.classList.toggle("abierto", abrir);  // Agrega o quita la clase 'abierto'
    toggle.setAttribute("aria-expanded", abrir ? "true" : "false");  // Avisa a lectores de pantalla si está abierto
    if (velo) velo.hidden = !abrir;  // Muestra u oculta el fondo
  }
  // Si existen el botón y el menú...
  if (toggle && sidebar) {
    // CONCEPTO · addEventListener('evento', función): 'cuando pase esto (clic, tecla, envío), ejecuta esta función'.
    toggle.addEventListener("click", () => menu(!sidebar.classList.contains("abierto")));  // Clic en ☰: abre o cierra
    if (velo) velo.addEventListener("click", () => menu(false));  // Clic en el fondo: cierra
    document.addEventListener("keydown", (e) => { if (e.key === "Escape") menu(false); });  // Tecla Esc: cierra
  }

  // ¿POR QUÉ ASÍ? Los mensajes se pueden cerrar a mano para que no tapen el formulario en un celular, pero no
  // desaparecen solos: un mensaje de error que se borra solo podría no alcanzar a leerse.
  // Cerrar mensajes
  document.querySelectorAll(".msg .cerrar").forEach((b) =>
    b.addEventListener("click", () => b.closest(".msg").remove())  // Botón × de cada mensaje: lo quita
  );  // Fin

  // Indicador de conexión (RF14)
  const indicador = document.getElementById("estado-conexion");
  // ¿POR QUÉ ASÍ? Borrador en localStorage del celular: en faena se pierde la señal; el reporte no se pierde y se envía
  // al volver la conexión. La sincronización automática completa quedó para una versión futura (CR-003).
  function pendientes() {
    // Cuenta borradores guardados (0 si el navegador no deja)
    // CONCEPTO · localStorage: pequeño almacenamiento del navegador que sobrevive al cerrar la página (por equipo y navegador).
    try { return Object.keys(localStorage).filter((k) => k.startsWith("borrador-")).length; } catch (e) { return 0; }
  }
  // Actualiza el indicador 'En línea / Sin conexión'
  function actualizarConexion() {
    if (!indicador) return;  // Si la página no lo tiene, nada
    const n = pendientes();  // Borradores pendientes
    // Si hay internet...
    if (navigator.onLine) {
      // ...muestra 'En línea' y los borradores
      indicador.textContent = "● En línea · " + n + (n === 1 ? " borrador" : " borradores");
      indicador.classList.remove("offline");  // Color normal
    } else {
      indicador.textContent = "⚠ Sin conexión";  // Sin internet
      indicador.classList.add("offline");  // Color de alerta
    }
  }
  window.addEventListener("online", actualizarConexion);  // Al volver internet, actualiza
  window.addEventListener("offline", actualizarConexion);  // Al perder internet, actualiza
  actualizarConexion();  // Al cargar la página, actualiza

  // ¿POR QUÉ ASÍ? El borrador guarda solo textos y números (no fotos, que pesan) y se borra únicamente cuando el
  // servidor CONFIRMA el registro con el mensaje verde. Si se borrara al apretar Enviar y el envío fallara por
  // falta de señal, el operador perdería lo escrito (defecto DEF-04). El uuid_envio viaja con el borrador para que
  // reenviarlo no duplique el reporte.
  // Borrador del reporte de entrega guardado en el navegador
  const form = document.getElementById("form-reporte");
  // Solo en el reporte de entrega
  if (form) {
    const CLAVE = "borrador-reporte-entrega";  // Nombre del borrador en el celular
    // Campos que se guardan en el borrador
    const campos = ["activo", "valor", "observaciones", "justificacion", "uuid_envio"];

    // Al volver del servidor: si hay mensaje de éxito, el reporte quedó registrado y se borra el borrador
    try {
      // Si se acaba de enviar el reporte...
      if (sessionStorage.getItem("reporte-enviado")) {
        sessionStorage.removeItem("reporte-enviado");  // ...se limpia la marca
        // ...y si el servidor confirmó con mensaje verde/azul...
        if (document.querySelector(".msg.success") || document.querySelector(".msg.info")) {
          localStorage.removeItem(CLAVE);  // ...se borra el borrador (ya no hace falta)
        }
      }
    } catch (e) {}  // Si el navegador no deja, se ignora

    // Restaurar borrador
    try {
      const guardado = JSON.parse(localStorage.getItem(CLAVE) || "null");  // Lee el borrador guardado
      // Si hay borrador y el formulario no vino con errores...
      if (guardado && !form.dataset.conErrores) {
        // ...rellena cada campo
        campos.forEach((c) => { if (guardado[c] && form.elements[c]) form.elements[c].value = guardado[c]; });
        // Si guardó la condición...
        if (guardado.condicion) {
          const r = form.querySelector('input[name="condicion"][value="' + guardado.condicion + '"]');  // ...busca esa opción
          if (r) r.checked = true;  // ...y la marca
        }
        document.getElementById("aviso-borrador").hidden = false;  // Muestra 'Se restauró un borrador'
      }
    } catch (e) { /* almacenamiento no disponible */ }  // Si falla, sigue sin borrador

    // Botón 'Guardar borrador'
    document.getElementById("btn-borrador").addEventListener("click", () => {
      const datos = {};  // Datos a guardar
      campos.forEach((c) => (datos[c] = form.elements[c].value));  // Copia cada campo
      const cond = form.querySelector('input[name="condicion"]:checked');  // Condición marcada
      datos.condicion = cond ? cond.value : "";  // La guarda (o vacía)
      // Intenta guardar
      try {
        localStorage.setItem(CLAVE, JSON.stringify(datos));  // Guarda en el celular
        // Avisa (las fotos no se guardan: pesan mucho)
        mostrarAviso("Borrador guardado en este dispositivo. Las fotos deben adjuntarse al enviar.");
      // Si no se pudo...
      } catch (e) {
        mostrarAviso("No se pudo guardar el borrador en este navegador.");  // ...avisa
      }
      actualizarConexion();  // Actualiza el contador
    });

    // Al apretar 'Enviar reporte'...
    form.addEventListener("submit", (ev) => {
      // ...si no hay internet...
      if (!navigator.onLine) {
        ev.preventDefault();  // ...no envía
        document.getElementById("btn-borrador").click();  // ...guarda borrador
        mostrarAviso("Sin conexión: el reporte quedó como borrador. Envíelo al recuperar la conexión.");  // ...y avisa
        return;  // Termina
      }
      // El borrador NO se borra aquí: se conserva hasta que el servidor confirme el registro (DEF-04)
      try { sessionStorage.setItem("reporte-enviado", "1"); } catch (e) {}
    });


    // ¿POR QUÉ ASÍ? Las últimas lecturas vienen en un bloque JSON dentro de la página (json_script de Django):
    // mostrar 'última lectura: 9.620 km' al elegir el equipo evita errores de tipeo sin hacer una consulta extra
    // al servidor.
    // Mostrar la última lectura del activo elegido
    const ultimas = JSON.parse(document.getElementById("ultimas-lecturas").textContent);
    const ayuda = document.getElementById("ultima-lectura");  // Texto bajo el campo de lectura
    // Muestra la última lectura del equipo elegido
    function mostrarUltima() {
      const v = ultimas[form.elements.activo.value];  // Busca la lectura de ese equipo
      ayuda.textContent = v ? "Última lectura registrada: " + v : "";  // La muestra (o nada)
    }
    form.elements.activo.addEventListener("change", mostrarUltima);  // Al cambiar de equipo, actualiza
    mostrarUltima();  // Al cargar, también
  }

  // ¿POR QUÉ ASÍ? Mejora progresiva: el HTML trae los 3 pasos visibles y aquí se muestran de a uno. Si el
  // JavaScript falla o está desactivado, el formulario sigue funcionando completo. Si el servidor devuelve un
  // error, se abre el paso donde está, para que el operador no lo busque.
  // Formulario por pasos (RN-02). Sin JavaScript se ven todos los pasos y el formulario igual funciona.
  const pasos = document.querySelectorAll("#form-reporte .paso");
  // Si la página tiene pasos...
  if (pasos.length) {
    const formPasos = document.getElementById("form-reporte");  // Formulario del reporte
    const indicador = formPasos.querySelectorAll(".pasos-indicador li");  // Indicador '1. Equipo · 2. Revisión · 3. Fotos'
    formPasos.classList.add("con-pasos");  // Activa el estilo de pasos
    // Muestra solo el paso n
    function mostrarPaso(n) {
      pasos.forEach((p) => (p.hidden = Number(p.dataset.paso) !== n));  // Oculta los demás pasos
      // Marca el paso actual en el indicador
      indicador.forEach((li) => {
        const activo = Number(li.dataset.ir) === n;  // ¿Es el actual?
        li.classList.toggle("actual", activo);  // Lo resalta
        // Avisa al lector de pantalla
        if (activo) li.setAttribute("aria-current", "step"); else li.removeAttribute("aria-current");
      });
      const primero = formPasos.querySelector('.paso[data-paso="' + n + '"] legend');  // Título del paso
      if (primero) primero.scrollIntoView({ block: "nearest" });  // Lo deja a la vista
    }
    let actual = 1;  // Empieza en el paso 1
    // Si el servidor devolvió errores, abrir el primer paso que tenga uno (lo escrito se mantiene)
    const conError = formPasos.querySelector(".paso .campo-error");
    if (conError) actual = Number(conError.closest(".paso").dataset.paso);  // Si hay un error, abre el paso donde está
    mostrarPaso(actual);  // Muestra el paso
    // Botón Siguiente
    formPasos.querySelectorAll("[data-siguiente]").forEach((b) => b.addEventListener("click", () => mostrarPaso(++actual)));
    // Botón Anterior
    formPasos.querySelectorAll("[data-anterior]").forEach((b) => b.addEventListener("click", () => mostrarPaso(--actual)));
    // Clic en el indicador: va a ese paso
    indicador.forEach((li) => li.addEventListener("click", () => { actual = Number(li.dataset.ir); mostrarPaso(actual); }));
  }

  // ¿POR QUÉ ASÍ? Los avisos creados desde JavaScript usan las MISMAS clases que los mensajes del servidor (.msg
  // info): se ven iguales y el usuario no distingue de dónde vienen.
  // Muestra un mensaje azul creado desde JavaScript
  function mostrarAviso(texto) {
    const cont = document.querySelector(".mensajes") || document.querySelector(".contenido");  // Dónde ponerlo
    const div = document.createElement("div");  // Crea el mensaje
    div.className = "msg info";  // Estilo informativo
    div.setAttribute("role", "status");  // Lectores de pantalla lo anuncian
    // Estructura del mensaje
    div.innerHTML = '<div class="icono">i</div><div class="texto"><b>Información</b></div><button class="cerrar" aria-label="Cerrar">×</button>';
    div.querySelector(".texto").append(texto);  // Agrega el texto (como texto, no HTML: evita XSS)
    div.querySelector(".cerrar").addEventListener("click", () => div.remove());  // Botón ×
    cont.prepend(div);  // Lo pone primero
  }

  // ¿POR QUÉ ASÍ? Se usa el elemento <dialog> nativo del navegador para confirmar acciones que no se pueden
  // deshacer (cerrar OT): es accesible con teclado y lector de pantalla.
  // Alternativa descartada: confirm() de JavaScript; no se puede personalizar el texto de los botones ni el
  // estilo, y en algunos celulares se bloquea.
  // Ventanas de confirmación (ej. cerrar OT)
  document.querySelectorAll("[data-confirmar]").forEach((btn) => {
    // Botones que piden confirmación
    btn.addEventListener("click", (ev) => {
      const dialogo = document.getElementById(btn.dataset.confirmar);  // Su ventana de diálogo
      if (!dialogo) return;  // Si no existe, sigue normal
      ev.preventDefault();  // Detiene el envío
      dialogo.showModal();  // Abre la ventana
      // Botón Aceptar...
      dialogo.querySelector("[data-aceptar]").onclick = () => {
        dialogo.close();  // ...cierra
        const form = btn.form;  // Formulario del botón
        const accion = document.createElement("input");  // Campo oculto con la acción
        accion.type = "hidden"; accion.name = btn.name; accion.value = btn.value;  // Nombre y valor del botón
        form.append(accion);  // Se agrega
        form.submit();  // ...y envía
      };
      dialogo.querySelector("[data-cancelar]").onclick = () => dialogo.close();  // Cancelar: cierra sin hacer nada
    });
  });

  // ¿POR QUÉ ASÍ? Se copia una fila desde un <template> y se suma 1 al contador TOTAL_FORMS: es exactamente lo que
  // el formset de Django espera recibir. Así se agregan repuestos sin recargar la página, la fila nueva recibe los
  // mismos filtros (prepararCampos) y el servidor sigue validando cada fila.
  // Agregar filas de repuestos (formset)
  const btnItem = document.getElementById("agregar-item");
  // Botón 'Agregar ítem' de la OT
  if (btnItem) {
    // Al apretarlo...
    btnItem.addEventListener("click", () => {
      const total = document.getElementById("id_items-TOTAL_FORMS");  // Contador de filas del formset de Django
      const n = parseInt(total.value, 10);  // Filas actuales
      // Copia la fila plantilla
      const fila = document.getElementById("plantilla-item").content.firstElementChild.cloneNode(true);
      fila.innerHTML = fila.innerHTML.replace(/__prefix__/g, n);  // Le pone el número de fila
      document.querySelector("#tabla-items tbody").append(fila);  // La agrega a la tabla
      prepararCampos(fila);  // filtros y teclado numérico también en la fila nueva
      total.value = n + 1;  // Suma 1 al contador
    });
  }
  // ---------- v3: ayudas de uso ----------

  // ¿POR QUÉ ASÍ? Ayudas pensadas para el celular: ver la clave evita errores al escribir con el teclado táctil,
  // el aviso de Bloq Mayús evita intentos fallidos (que cuentan para el bloqueo) y desactivar el botón al enviar
  // evita el doble envío.
  // Inicio de sesión: mostrar contraseña, aviso de mayúsculas y evitar doble envío
  const login = document.getElementById("form-login");
  // Solo en el login
  if (login) {
    const clave = document.getElementById("id_password");  // Campo contraseña
    const ver = login.querySelector(".ver-clave");  // Botón 'Mostrar'
    // Si existen...
    if (ver && clave) {
      // Al apretar...
      ver.addEventListener("click", () => {
        const mostrar = clave.type === "password";  // ¿Está oculta?
        clave.type = mostrar ? "text" : "password";  // Muestra u oculta
        ver.textContent = mostrar ? "Ocultar" : "Mostrar";  // Cambia el texto
        ver.setAttribute("aria-pressed", mostrar ? "true" : "false");  // Avisa al lector de pantalla
        clave.focus();  // Vuelve al campo
      });
    }
    const mayus = document.getElementById("aviso-mayus");  // Aviso de Bloq Mayús
    // Si existen...
    if (mayus && clave) {
      // Al tocar teclas...
      ["keydown", "keyup"].forEach((ev) => clave.addEventListener(ev, (e) => {
        // ...muestra el aviso si Bloq Mayús está activo
        if (e.getModifierState) mayus.hidden = !e.getModifierState("CapsLock");
      }));
    }
    // Al enviar el login...
    login.addEventListener("submit", () => {
      const b = login.querySelector("[data-texto-envio]");  // Botón Ingresar
      // ...se desactiva (evita doble clic) y cambia a 'Ingresando…'
      if (b) { b.disabled = true; b.textContent = b.dataset.textoEnvio; }
    });
  }

  // ¿POR QUÉ ASÍ? El texto de la pregunta va en el propio botón (data-preguntar), así cualquier plantilla agrega
  // una confirmación sin escribir JavaScript nuevo. Al confirmar, se marca el botón y se repite el clic para que
  // el formulario se envíe normalmente.
  // Confirmación antes de acciones como «Desactivar»
  document.querySelectorAll("[data-preguntar]").forEach((btn) => {
    // Botones con pregunta de confirmación
    btn.addEventListener("click", (ev) => {
      if (btn.dataset.confirmado) return;  // Si ya confirmó, sigue
      ev.preventDefault();  // Detiene la acción
      const d = document.createElement("dialog");  // Crea una ventana
      d.className = "modal";  // Estilo
      d.innerHTML = '<div class="cabecera">Confirmar</div><div class="cuerpo"></div>' +  // Contenido de la ventana
        '<div class="pie"><button type="button" class="btn secundario" data-no>Cancelar</button>' +  // Botón Cancelar
        '<button type="button" class="btn primario" data-si>Sí, continuar</button></div>';  // Botón Sí
      d.querySelector(".cuerpo").textContent = btn.dataset.preguntar;  // Pregunta (como texto: evita XSS)
      document.body.append(d);  // La agrega a la página
      d.querySelector("[data-no]").onclick = () => { d.close(); d.remove(); };  // Cancelar: cierra y borra
      // Sí: marca confirmado y repite el clic
      d.querySelector("[data-si]").onclick = () => { btn.dataset.confirmado = "1"; d.close(); d.remove(); btn.click(); };
      d.addEventListener("cancel", () => d.remove());  // Esc: borra
      d.showModal();  // La muestra
    });
  });

  // ¿POR QUÉ ASÍ? Los filtros simples (vigentes/inactivos) se envían al elegir, sin botón extra: un toque menos en
  // el celular. Como es un formulario GET normal, sin JavaScript solo falta el envío automático.
  // Los filtros de tipo «Mostrar» se aplican apenas se elige una opción
  document.querySelectorAll("select[data-autoenviar]").forEach((sel) =>
    sel.addEventListener("change", () => sel.form && sel.form.submit())  // Filtros que se aplican al elegir (sin botón)
  );  // Fin

  // ¿POR QUÉ ASÍ? En el celular es más fácil tocar toda la fila que el código pequeño. El enlace real se mantiene
  // dentro de la fila para que funcione con teclado y lectores de pantalla; si el toque fue en un botón o enlace,
  // no se interfiere.
  // Toda la fila de la tabla abre el detalle (el enlace del código sigue funcionando con teclado)
  document.querySelectorAll("tr.fila-enlace[data-href]").forEach((tr) =>
    // Filas de tabla clicables
    tr.addEventListener("click", (e) => {
      if (e.target.closest("a, button, input, select, form")) return;  // Si el clic fue en un botón o enlace, no hace nada
      window.location.href = tr.dataset.href;  // Si no, va a la página de la fila
    })
  );  // Fin
  // v2.2.1: FILTROS MIENTRAS SE ESCRIBE. Ayudan a no equivocarse ANTES de enviar; la regla real sigue en el
  // servidor (forms.py y validadores.py), que rechaza igual cualquier dato malo.
  // ¿POR QUÉ ASÍ? Se limpia el texto en el evento 'input' y no bloqueando teclas con 'keydown': en Android el teclado
  // muchas veces no informa qué tecla se apretó, pero 'input' se dispara en todos los navegadores, también al pegar.
  // Alternativa descartada: el atributo HTML 'pattern' solo; avisa recién al enviar y no corrige lo que se pega.
  // Caracteres NO permitidos por tipo de campo (expresiones regulares con [^...] = 'todo lo que no sea esto').
  // ¿POR QUÉ ASÍ? Una tabla de reglas en un solo lugar (y no un 'if' por campo): agregar un tipo nuevo es una línea,
  // y las reglas coinciden con las de validadores.py en el servidor.
  const NO_PERMITIDO = {
    numero: /[^0-9]/g,                        // km, horas, costos, año, intervalo: solo dígitos
    rut: /[^0-9kK.\-]/g,                      // RUT: números, puntos, guion y K
    nombre: /[^A-Za-zÁÉÍÓÚÜÑáéíóúüñ' \-]/g,   // nombre y apellido: letras (con tildes), espacio, apóstrofo y guion
    codigo: /[^A-Za-z0-9\-]/g,                // patente / código y número de contrato: letras, números y guion
    usuario: /[^a-z0-9._\-]/g,                // nombre de usuario: minúsculas, números, punto, guion y guion bajo
    texto: /[<>]/g,                           // marca, faena, proveedor, ítem...: sin los signos < >
  };
  // Qué filtro le toca a cada campo según su nombre (los de repuestos se llaman items-0-descripcion, items-1-...).
  // ¿POR QUÉ ASÍ? Se decide por el NOMBRE del campo (el que pone Django) y no agregando atributos en cada plantilla:
  // así ningún formulario queda sin filtro por olvido y no hay que tocar el HTML.
  const FILTRO_POR_CAMPO = {
    rut: "rut", first_name: "nombre", last_name: "nombre", codigo: "codigo", numero: "codigo", username: "usuario",
    nombre: "texto", marca: "texto", combustible: "texto", faena: "texto", denominacion: "texto",
    descripcion: "texto", proveedor: "texto",
  };
  // Prepara los campos de una parte de la página (al cargar, y en cada fila nueva de repuestos).
  // ¿POR QUÉ ASÍ? Recibe 'raiz' (la página o una fila) para poder llamarla de nuevo cuando se agrega un repuesto:
  // la fila nueva queda con los mismos filtros que las que ya estaban.
  function prepararCampos(raiz) {
    // Los campos numéricos pasan a texto con teclado numérico: un input type="number" deja escribir "e", "-" o "."
    // y en ese caso entrega un valor vacío que no se puede limpiar. Con texto + inputmode el celular igual muestra
    // el teclado de números.
    raiz.querySelectorAll('input[type="number"]').forEach((el) => {
      el.type = "text";  // Campo de texto (así se puede leer y limpiar lo escrito)
      el.inputMode = "numeric";  // El celular igual muestra el teclado numérico
      el.setAttribute("pattern", "[0-9]*");  // En iPhone, fuerza el teclado de solo números
      el.dataset.filtro = "numero";  // Marca el campo para el filtro de solo dígitos
    });
    // Recorre los campos de texto y les asigna el filtro según su nombre.
    raiz.querySelectorAll("input[name], textarea[name]").forEach((el) => {
      // Quita el prefijo de las filas de repuestos (items-3-descripcion -> descripcion) para buscar en la tabla.
      const base = el.name.replace(/^items-(\d+|__prefix__)-/, "");
      // En el inicio de sesión no se toca el usuario: debe escribirse tal como se creó la cuenta (mayúsculas incluidas).
      // ¿POR QUÉ ASÍ? Si el filtro pasara 'JPerez' a 'jperez' en el login, una cuenta antigua creada con mayúsculas
      // no podría entrar. El formato del usuario se controla al CREAR la cuenta, no al ingresar.
      if (el.closest("#form-login")) return;
      // Si el campo aún no tiene filtro y su nombre está en la tabla, se le asigna.
      if (!el.dataset.filtro && FILTRO_POR_CAMPO[base]) el.dataset.filtro = FILTRO_POR_CAMPO[base];
    });
  }
  prepararCampos(document);  // Prepara todos los campos de la página al cargarla
  // Qué se le explica al usuario cuando se quita algo de lo que escribió (así no se pierde un carácter "sin avisar").
  // ¿POR QUÉ ASÍ? Si un carácter desaparece sin explicación, el usuario cree que el teclado falló y lo vuelve a
  // escribir. Un mensaje corto le dice QUÉ se permite (observación de la segunda revisión del equipo, v2.2.1).
  const MOTIVO = {
    numero: "Solo números enteros, sin puntos, comas ni signos.",
    rut: "Solo números, puntos, guion y K.",
    nombre: "Solo letras, espacios, apóstrofo (') y guion.",
    codigo: "Solo letras, números y guion.",
    usuario: "Solo minúsculas, números, punto, guion y guion bajo.",
    texto: "No se permiten los signos < >.",
  };
  // Muestra el motivo debajo del campo por unos segundos (role=status: los lectores de pantalla lo anuncian).
  // ¿POR QUÉ ASÍ? El aviso aparece JUNTO al campo (no una ventana emergente que interrumpe) y se borra solo a los
  // 4 segundos porque es una ayuda, no un error: el dato ya quedó corregido.
  function avisarFiltro(el, texto) {
    let aviso = el.parentNode.querySelector(".aviso-filtro");  // ¿Ya hay un aviso en este campo?
    if (!aviso) {  // Si no hay, se crea uno
      aviso = document.createElement("div");  // Caja del aviso
      aviso.className = "ayuda aviso-filtro";  // Estilo de ayuda en color ámbar (style.css)
      aviso.setAttribute("role", "status");  // El lector de pantalla lo lee sin interrumpir
      el.insertAdjacentElement("afterend", aviso);  // Se pone justo debajo del campo
    }
    aviso.textContent = texto;  // textContent (no innerHTML): el texto nunca se interpreta como HTML
    clearTimeout(aviso._t);  // Si ya había un temporizador (se siguió escribiendo), se reinicia
    aviso._t = setTimeout(() => aviso.remove(), 4000);  // Desaparece a los 4 segundos
  }
  // Cada vez que cambia el contenido de un campo con filtro, se quitan los caracteres no permitidos.
  // ¿POR QUÉ ASÍ? Un solo escuchador para todo el documento (delegación de eventos) en vez de uno por campo:
  // funciona también con las filas de repuestos agregadas después y gasta menos memoria.
  document.addEventListener("input", (e) => {
    const el = e.target;  // Campo donde se escribió
    const tipo = el && el.dataset ? el.dataset.filtro : "";  // Qué filtro tiene (o vacío)
    if (!tipo || !NO_PERMITIDO[tipo]) return;  // Campo sin filtro: no se hace nada
    let texto = tipo === "usuario" ? el.value.toLowerCase() : el.value;  // El usuario se guarda en minúsculas
    let motivo = MOTIVO[tipo];  // Mensaje que se mostrará si se quita algo
    // ¿POR QUÉ ASÍ? En los números se reconocen dos casos comunes al PEGAR desde Excel o un correo, para corregirlos
    // bien en vez de solo borrar caracteres (borrar el punto de '9,5' daría 95, un error grave en km u horas).
    if (tipo === "numero") {
      const v = texto.trim();  // Sin espacios a los lados
      // Pegado con separador de miles (9.500 o 1.234.567): se quitan los puntos y queda el número correcto.
      if (/^\d{1,3}([.,]\d{3})+$/.test(v)) { texto = v.replace(/[.,]/g, ""); motivo = ""; }
      // Pegado con decimales (9,5): se deja la parte entera y se avisa (km, horas y pesos son enteros).
      else if (/^\d+[.,]\d{1,2}$/.test(v)) { texto = v.split(/[.,]/)[0]; motivo = "Solo números enteros: se quitaron los decimales."; }
    }
    let limpio = texto.replace(NO_PERMITIDO[tipo], "");  // Quita todos los caracteres no permitidos
    if (tipo === "rut" || tipo === "codigo") limpio = limpio.toUpperCase();  // RUT y patentes en MAYÚSCULAS (k -> K)
    if (limpio === el.value) return;  // Nada que cambiar: se sale sin tocar el campo (el cursor no salta)
    // Mantiene el cursor donde estaba (si no, saltaría al final al quitar un carácter del medio).
    const quitados = el.value.length - limpio.length;  // Cuántos caracteres se quitaron
    const cursor = Math.max((el.selectionStart || limpio.length) - quitados, 0);  // Nueva posición del cursor
    // Solo se avisa si se QUITÓ algo (pasar a mayúscula o a minúscula no necesita aviso).
    const seQuitoAlgo = limpio.toLowerCase() !== el.value.toLowerCase();
    el.value = limpio;  // Deja el texto limpio en el campo
    try { el.setSelectionRange(cursor, cursor); } catch (err) { /* algunos tipos de campo no lo permiten */ }
    if (seQuitoAlgo && motivo) avisarFiltro(el, motivo);  // Explica qué se quitó y por qué
  });
  // ¿POR QUÉ ASÍ? Se avisa al ELEGIR las fotos y no después de subirlas: en faena la señal es lenta y subir 5
  // fotos para que el servidor las rechace hace perder minutos. setCustomValidity usa el mensaje nativo del
  // navegador e impide enviar. El servidor vuelve a revisar todo igual.
  // v2.2: FOTOS. Avisa al elegir si son más de las permitidas, pesan más de 5 MB o no son JPG/PNG/WEBP.
  // Es solo una ayuda: el servidor vuelve a revisar todo (validar_imagen y MultipleImageField en forms.py).
  document.addEventListener("change", (e) => {
    const campo = e.target;  // Campo que cambió
    if (!campo || campo.type !== "file" || !campo.dataset.maxFotos) return;  // Solo campos de fotos con máximo
    const maximo = parseInt(campo.dataset.maxFotos, 10);  // Máximo permitido
    const archivos = Array.from(campo.files || []);  // Fotos elegidas
    let error = "";  // Sin error
    if (archivos.length > maximo) error = `Puede subir como máximo ${maximo} foto(s).`;  // Demasiadas
    // Alguna pesa más de 5 MB
    else if (archivos.some((a) => a.size > 5 * 1024 * 1024)) error = "Cada foto debe pesar como máximo 5 MB.";
    else if (archivos.some((a) => !["image/jpeg", "image/png", "image/webp"].includes(a.type)))  // Algún formato no permitido
      error = "Las fotos deben ser JPG, PNG o WEBP.";  // Mensaje
    // setCustomValidity hace que el navegador no deje enviar el formulario y muestre el mensaje.
    campo.setCustomValidity(error);
    if (error) campo.reportValidity();  // Muestra el mensaje al momento
  });
  // v2.3: REGISTRAR EQUIPO. El modelo depende de la marca y la ayuda de la patente depende del año.
  // ¿POR QUÉ ASÍ? Todo se arma en el navegador con el catálogo que ya viene en la página (json_script): elegir una
  // marca no hace una petición al servidor, así funciona igual con mala señal. Sin JavaScript el formulario sigue
  // funcionando: el desplegable muestra todos los modelos agrupados por marca y el servidor revisa que coincidan.
  // Alternativa descartada: pedir los modelos al servidor con fetch() al cambiar la marca; agrega una ruta nueva y
  // una espera en cada cambio, para un catálogo que pesa pocos KB.
  const datosModelos = document.getElementById("catalogo-modelos");  // JSON {marca: [modelos]} (solo en esta página)
  const selMarca = document.getElementById("id_marca");  // Desplegable de marca
  const selModelo = document.getElementById("id_modelo");  // Desplegable de modelo
  if (datosModelos && selMarca && selModelo) {
    // Se guarda una copia de los grupos originales (<optgroup>): incluyen el modelo antiguo de un equipo que se edita.
    const gruposOriginales = Array.from(selModelo.querySelectorAll("optgroup")).map((g) => g.cloneNode(true));
    // Deja en el desplegable de modelo solo los modelos de la marca elegida.
    const mostrarModelos = () => {
      const marca = selMarca.value;  // Marca elegida
      const elegido = selModelo.value;  // Modelo que estaba elegido (para no perderlo si sigue siendo válido)
      selModelo.innerHTML = "";  // Vacía la lista
      // Primera opción: indica qué hacer
      selModelo.add(new Option(marca ? "Seleccione el modelo…" : "Seleccione primero la marca…", ""));
      // Modelos de esa marca: se toman de los grupos originales (catálogo + modelo antiguo del equipo).
      gruposOriginales.filter((g) => g.label === marca).forEach((g) => {
        g.querySelectorAll("option").forEach((o) => selModelo.add(new Option(o.textContent, o.value)));
      });
      // Si el modelo elegido sigue en la lista, se deja marcado; si no, queda en 'Seleccione…'.
      selModelo.value = Array.from(selModelo.options).some((o) => o.value === elegido) ? elegido : "";
      selModelo.disabled = !marca;  // Sin marca no se puede elegir modelo (evita combinaciones sin sentido)
    };
    selMarca.addEventListener("change", mostrarModelos);  // Cada vez que cambia la marca
    mostrarModelos();  // Al cargar la página (ej. al volver con errores, la marca ya viene elegida)
    // Un <select> deshabilitado NO se envía: antes de enviar se habilita para que el servidor reciba el modelo.
    selModelo.form.addEventListener("submit", () => { selModelo.disabled = false; });
  }

  // Ayuda del formato de patente según el año (la regla real está en catalogo_vehiculos.py).
  // ¿POR QUÉ ASÍ? Se muestra el formato esperado ANTES de enviar y se indica si lo escrito calza: el usuario corrige al
  // momento en vez de descubrirlo con un error al guardar. Las expresiones son las mismas que usa el servidor.
  const ayudaPatente = document.getElementById("ayuda-patente");  // Párrafo de ayuda (solo en esta página)
  const campoCodigo = document.getElementById("id_codigo");  // Patente o código interno
  const selAnio = document.getElementById("id_anio");  // Año del equipo
  if (ayudaPatente && campoCodigo && selAnio) {
    const NUEVA = /^[BCDFGHJKLPRSTVWXYZ]{4}\d{2}$/;  // Formato nuevo: BCDF12 (4 letras sin vocales + 2 números)
    const ANTIGUA = /^[A-Z]{2}\d{4}$/;  // Formato antiguo: AB1234 (2 letras + 4 números)
    const anioNueva = parseInt(ayudaPatente.dataset.anioNueva, 10);  // Primer año del formato nuevo (2007)
    const anioAntigua = parseInt(ayudaPatente.dataset.anioAntigua, 10);  // Último año del formato antiguo (2007)
    const actualizarAyuda = () => {
      const marcado = document.querySelector('input[name="identificacion"]:checked');  // Patente o código interno
      if (!marcado || marcado.value !== "patente") { ayudaPatente.hidden = true; return; }  // Código interno: sin ayuda
      ayudaPatente.hidden = false;  // Patente: se muestra la ayuda
      const anio = parseInt(selAnio.value, 10);  // Año elegido (NaN si no hay)
      if (!anio) { ayudaPatente.textContent = "Elija el año del equipo para saber el formato de la patente."; return; }
      // Formato(s) que corresponden a ese año
      const valeNueva = anio >= anioNueva, valeAntigua = anio <= anioAntigua;
      const ejemplo = valeNueva && valeAntigua ? "AB1234 (antiguo) o BCDF12 (nuevo)"
        : valeNueva ? "4 letras sin vocales y 2 números (ej. BCDF12)" : "2 letras y 4 números (ej. AB1234)";
      const patente = campoCodigo.value.replace(/[\s.\-·]/g, "").toUpperCase();  // Igual que compactar_patente()
      const calza = (valeNueva && NUEVA.test(patente)) || (valeAntigua && ANTIGUA.test(patente));
      // Texto: formato esperado + si lo escrito calza o no (con símbolo + texto, no solo color).
      ayudaPatente.textContent = `Patente para un equipo ${anio}: ${ejemplo}.` +
        (patente ? (calza ? " ✓ El formato es correcto." : " ⚠ El formato no corresponde a ese año.") : "");
    };
    // Se actualiza al cambiar la identificación, el año o al escribir la patente.
    document.querySelectorAll('input[name="identificacion"]').forEach((r) => r.addEventListener("change", actualizarAyuda));
    selAnio.addEventListener("change", actualizarAyuda);
    campoCodigo.addEventListener("input", actualizarAyuda);
    actualizarAyuda();  // Al cargar la página
  }

  // v2.3: NUEVO AVISO. Muestra solo el desplegable del destino elegido (persona, faena o rol).
  // ¿POR QUÉ ASÍ? Ocultar los otros dos evita que el usuario llene uno que no se usará. Es solo ayuda visual: sin
  // JavaScript se ven los tres y el servidor (AvisoManualForm.clean) igual exige el que corresponde.
  const formAviso = document.getElementById("form-aviso");
  if (formAviso) {
    const mostrarDestino = () => {
      const marcado = formAviso.querySelector('input[name="destino"]:checked');  // Opción elegida
      formAviso.querySelectorAll("[data-destino]").forEach((bloque) => {
        bloque.hidden = !marcado || bloque.dataset.destino !== marcado.value;  // Oculta los que no corresponden
      });
    };
    formAviso.querySelectorAll('input[name="destino"]').forEach((r) => r.addEventListener("change", mostrarDestino));
    mostrarDestino();  // Al cargar (y al volver con errores, respeta lo elegido)
  }
})();
