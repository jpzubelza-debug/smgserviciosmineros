/* Operaciones › Dotación requerida por centro de costo.
 * 1) Centros de costos › pestaña «Dotación requerida» (#centros/dotacion?cc=101): cuántas personas hacen falta de cada
 *    función del catálogo de Personal (acá no se crean funciones, solo se cargan cantidades). Vacío = sin requisito.
 * 2) Tarja general › «Control de dotación»: panel lateral de solo lectura que compara esa dotación con la asignada en
 *    la tarja (dotación al cierre del día, como Próximos movimientos) para un centro de costo y una fecha. Se recalcula
 *    cuando la tarja avisa un cambio (evento 'tarja:cambio': celdas, horas, importación o rol del turno).
 * La tarja no distingue día / noche: la cantidad es única por función (turno 'todos'). Faltantes y roles fuera de la
 * dotación son solo aviso. Servidor: dotacion_requerida.py. Componentes del design system (/ui/app.css).
 */
(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const e = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const ic = (n, c = '') => `<svg class="i ${c}" aria-hidden="true"><use href="#i-${n}"/></svg>`;
  const toast = (msg, tipo = 'info') => (typeof showToast === 'function' ? showToast(e(msg), tipo) : alert(msg));
  const puede = (panel, accion) => (typeof opPuede === 'function' ? opPuede(panel, accion) : true);
  const tienePanel = (panel) => (typeof opTienePanel === 'function' ? opTienePanel(panel) : true);
  const fCorta = (f) => (f ? `${f.slice(8, 10)}/${f.slice(5, 7)}/${f.slice(2, 4)}` : '');
  const plural = (n, uno, varios) => `${n} ${n === 1 ? uno : varios}`;

  async function api(url, metodo = 'GET', cuerpo) {
    const op = { method: metodo, credentials: 'same-origin', headers: {} };
    if (cuerpo !== undefined) { op.headers['Content-Type'] = 'application/json'; op.body = JSON.stringify(cuerpo); }
    let res;
    try { res = await fetch(url, op); } catch (err) { throw new Error('No se pudo conectar con el servidor.'); }
    let data = null;
    try { data = await res.json(); } catch (err) { data = null; }
    if (!res.ok) {
      const d = data && data.detail;
      throw new Error(typeof d === 'string' ? d : `Error ${res.status} del servidor.`);
    }
    return data;
  }

  /* Cantidad requerida de una función. filas: { 'funcionId|turno': cantidad } (solo las guardadas).
   * modo 'todos' → la de 'todos'; modo 'split' → la del turno y, si no hay, la de 'todos'; sin fila → 0.
   * Un 0 guardado para un turno no hereda de la base. Espejo exacto de dotacion_requerida.requerido(). */
  function requerido(filas, funcionId, turno = 'todos', modo = 'todos') {
    if (modo === 'split' && (turno === 'dia' || turno === 'noche')) {
      const propio = filas[`${funcionId}|${turno}`];
      if (propio !== undefined && propio !== null) return propio;
    }
    return filas[`${funcionId}|todos`] || 0;
  }

  // ================================================================== 1) Centros de costos › Dotación requerida
  const C = { centros: null, cc: null, datos: null, valores: {}, original: {}, cargando: false };
  const sucio = () => JSON.stringify(C.valores) !== JSON.stringify(C.original);
  const ccDelHash = () => { const m = location.hash.match(/[?&]cc=(\d+)/); return m ? Number(m[1]) : null; };

  function vista(sub) {
    const enDot = sub === 'dotacion';
    document.querySelectorAll('#cc-tabs [data-cc-tab]').forEach((b) => {
      const on = (b.dataset.ccTab === 'dotacion') === enDot;
      b.setAttribute('aria-pressed', String(on)); b.setAttribute('aria-selected', String(on));
    });
    if ($('cc-listado')) $('cc-listado').hidden = enDot;
    if ($('cc-nuevo')) $('cc-nuevo').style.display = enDot ? 'none' : '';
    if ($('ccd-root')) $('ccd-root').hidden = !enDot;
    if ($('cc-sub')) $('cc-sub').textContent = enDot ? 'Personas requeridas por función en cada centro de costo' : 'Obras disponibles para los partes diarios';
    if (enDot) abrirConfig().catch((err) => toast(err.message, 'error'));
  }

  async function abrirConfig() {
    const raiz = $('ccd-root');
    if (!raiz) return;
    if (!C.centros) {
      raiz.innerHTML = '<section class="card"><div class="empty-state">Cargando…</div></section>';
      const r = await api('/operaciones/centros-costos');
      C.centros = (r.data || []).map((c) => ({ id: c.id, nombre: c.nombre })).sort((a, b) => a.id - b.id);
    }
    const pedido = ccDelHash();
    const cc = (pedido && C.centros.some((c) => c.id === pedido)) ? pedido : (C.cc || (C.centros[0] && C.centros[0].id));
    if (!cc) { raiz.innerHTML = '<section class="card"><div class="empty-state"><b>No hay centros de costo activos</b></div></section>'; return; }
    if (cc !== C.cc || !C.datos) await cargarConfig(cc); else renderConfig();
  }

  async function cargarConfig(cc) {
    C.cargando = true;
    try {
      C.datos = await api(`/operaciones/centros-costos/${cc}/dotacion`);
      C.cc = cc;
      C.valores = {};
      C.datos.requerida.filter((r) => r.turno === 'todos').forEach((r) => { C.valores[r.funcion_id] = String(r.cantidad); });
      C.original = { ...C.valores };
      history.replaceState(null, '', `#centros/dotacion?cc=${cc}`);
    } finally { C.cargando = false; }
    renderConfig();
  }

  function totalConfig() {
    return Object.values(C.valores).reduce((a, v) => a + (Number(v) || 0), 0);
  }

  function renderConfig() {
    const d = C.datos;
    const editable = puede('centros_costos', 'editar');
    const filas = d.funciones.map((f) => `<tr>
        <td>${e(f.nombre)}${f.activo ? '' : ' <span class="chip chip-warn" title="La función está dada de baja en Personal; la dotación cargada se conserva hasta que la borres">Dada de baja</span>'}</td>
        <td class="right"><input type="number" class="input input-sm num dot-cant" min="0" max="999" step="1" inputmode="numeric" placeholder="—"
          data-ccd-f="${f.id}" value="${e(C.valores[f.id] ?? '')}" aria-label="Personas requeridas de ${e(f.nombre)}"${editable ? '' : ' disabled'}></td></tr>`).join('');
    $('ccd-root').innerHTML = `
      <section class="card" aria-label="Dotación requerida">
        <div class="toolbar">
          <select class="chip-select on" id="ccd-cc" aria-label="Centro de costo">${C.centros.map((c) => `<option value="${c.id}" ${c.id === C.cc ? 'selected' : ''}>${c.id} - ${e(c.nombre)}</option>`).join('')}</select>
          <span class="spacer"></span>
          ${editable ? `<button type="button" class="btn btn-ghost btn-sm" id="ccd-descartar" hidden>Descartar cambios</button>
          <button type="button" class="btn btn-primary btn-sm" id="ccd-guardar">${ic('check', 'i-sm')}Guardar dotación</button>` : '<span class="muted">Solo consulta</span>'}
        </div>
        <p class="help" style="padding: 0 16px 12px">Cantidad de personas de cada función que necesita el centro de costo, igual en todos los turnos.
          Las funciones son las de Personal › Funciones / roles. Vacío = sin requisito. El control contra lo asignado está en Tarja general › Control de dotación.</p>
        ${d.funciones.length ? `<div class="table-wrap is-auto" data-sin-limite><table class="tbl tbl-static">
          <thead><tr><th>Función (Personal)</th><th class="right" style="width:140px">Requerido</th></tr></thead>
          <tbody>${filas}</tbody>
          <tfoot><tr><td><b>Total dotación</b></td><td class="right num"><b id="ccd-total">${totalConfig()}</b></td></tr></tfoot>
        </table></div>` : '<div class="empty-state"><b>No hay funciones en Personal</b>Cargalas en Personal › Más acciones › Funciones / roles.</div>'}
      </section>`;
    $('ccd-cc').addEventListener('change', (ev) => {
      const nuevo = Number(ev.target.value);
      if (sucio() && !confirm('Hay cambios sin guardar en la dotación de este centro de costo. ¿Descartarlos?')) { ev.target.value = String(C.cc); return; }
      cargarConfig(nuevo).catch((err) => toast(err.message, 'error'));
    });
    $('ccd-root').querySelectorAll('[data-ccd-f]').forEach((inp) => inp.addEventListener('input', () => {
      const v = inp.value.trim();
      if (v === '') delete C.valores[inp.dataset.ccdF]; else C.valores[inp.dataset.ccdF] = v;
      $('ccd-total').textContent = totalConfig();
      if ($('ccd-descartar')) $('ccd-descartar').hidden = !sucio();
    }));
    if ($('ccd-descartar')) $('ccd-descartar').addEventListener('click', () => { C.valores = { ...C.original }; renderConfig(); });
    if ($('ccd-guardar')) $('ccd-guardar').addEventListener('click', guardarConfig);
  }

  async function guardarConfig() {
    const malos = Object.entries(C.valores).filter(([, v]) => !/^\d{1,3}$/.test(v));
    if (malos.length) { toast('Las cantidades deben ser números enteros entre 0 y 999.', 'error'); return; }
    const boton = $('ccd-guardar');
    boton.disabled = true;
    try {
      const requerida = Object.entries(C.valores).map(([fid, v]) => ({ funcion_id: Number(fid), turno: 'todos', cantidad: Number(v) }));
      C.datos = await api(`/operaciones/centros-costos/${C.cc}/dotacion`, 'PUT', { modo: 'todos', requerida });
      C.valores = {};
      C.datos.requerida.filter((r) => r.turno === 'todos').forEach((r) => { C.valores[r.funcion_id] = String(r.cantidad); });
      C.original = { ...C.valores };
      P.op = null;  // el combo del panel de la tarja vuelve a pedir qué centros tienen dotación (con_dotacion)
      renderConfig();
      toast('Dotación guardada.', 'success');
    } catch (err) {
      toast(err.message, 'error');
      boton.disabled = false;
    }
  }

  function instalarConfig() {
    const tabs = $('cc-tabs');
    if (!tabs) return;
    tabs.addEventListener('click', (ev) => {
      const b = ev.target.closest('[data-cc-tab]');
      if (!b) return;
      if (b.dataset.ccTab === 'dotacion') location.hash = C.cc ? `#centros/dotacion?cc=${C.cc}` : '#centros/dotacion';
      else {
        if (sucio() && !confirm('Hay cambios sin guardar en la dotación. ¿Descartarlos?')) return;
        C.valores = { ...C.original };
        location.hash = '#centros';
      }
    });
    window.addEventListener('beforeunload', (ev) => { if (!$('ccd-root')?.hidden && sucio()) { ev.preventDefault(); ev.returnValue = ''; } });
  }

  // ================================================================== 2) Tarja › panel «Control de dotación»
  const P = { abierto: false, op: null, cc: '', fecha: '', datos: null, timer: null, pedido: 0 };

  function montarPanel() {
    if ($('tjd-panel')) return;
    const scrim = document.createElement('div');
    scrim.className = 'scrim scrim-fade';
    scrim.id = 'tjd-scrim';
    const panel = document.createElement('aside');
    panel.className = 'drawer drawer-slide';
    panel.id = 'tjd-panel';
    panel.setAttribute('role', 'dialog');
    panel.setAttribute('aria-labelledby', 'tjd-titulo');
    panel.setAttribute('aria-hidden', 'true');
    panel.innerHTML = `
      <div class="drawer-head" style="flex-direction: column; align-items: stretch">
        <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:12px">
          <div><h2 id="tjd-titulo">Control de dotación</h2><p id="tjd-sub">Requerido contra asignado en la tarja</p></div>
          <button type="button" class="btn btn-ghost btn-icon" id="tjd-x" aria-label="Cerrar">${ic('x')}</button>
        </div>
        <div class="chip-row" style="margin-top:10px">
          <select class="chip-select" id="tjd-cc" aria-label="Centro de costo" style="max-width: 230px"></select>
          <input type="date" class="input input-sm" id="tjd-fecha" aria-label="Fecha">
        </div>
        <div class="chip-row" id="tjd-chips" style="margin-top:10px"></div>
      </div>
      <div class="drawer-body" id="tjd-body"></div>
      <div class="drawer-foot">
        <button type="button" class="btn" id="tjd-cerrar">Cerrar</button>
        <button type="button" class="btn btn-primary" id="tjd-config" title="Centros de costos › Dotación requerida">${ic('settings', 'i-sm')}Configurar</button>
      </div>`;
    document.body.append(scrim, panel);
    scrim.addEventListener('click', cerrarPanel);
    $('tjd-x').addEventListener('click', cerrarPanel);
    $('tjd-cerrar').addEventListener('click', cerrarPanel);
    $('tjd-cc').addEventListener('change', (ev) => { P.cc = ev.target.value; cargarPanel(); });
    $('tjd-fecha').addEventListener('change', (ev) => { if (ev.target.value) { P.fecha = ev.target.value; cargarPanel(); } });
    $('tjd-config').addEventListener('click', () => {
      cerrarPanel();
      location.hash = `#centros/dotacion?cc=${P.cc}`;
    });
    $('tjd-config').hidden = !tienePanel('centros_costos');
    document.addEventListener('keydown', (ev) => {
      if (ev.key === 'Escape' && P.abierto && !(window.SMG && SMG.menuActual && SMG.menuActual())) { ev.stopPropagation(); cerrarPanel(); }
    }, true);
  }

  async function abrirPanel() {
    montarPanel();
    try {
      if (!P.op) P.op = await api('/api/tarja/opciones');
    } catch (err) { toast(err.message, 'error'); return; }
    const activos = (P.op.centros_costos || []).filter((c) => c.activo !== 0).sort((a, b) => a.id - b.id);
    const con = activos.filter((c) => c.con_dotacion);
    const sin = activos.filter((c) => !c.con_dotacion);
    const ctx = typeof window.TarjaContexto === 'function' ? window.TarjaContexto() : {};
    const valido = (c) => activos.some((x) => String(x.id) === String(c));
    // Por defecto cae en un CC con dotación cargada, para no abrir el panel vacío.
    const porDefecto = String((con[0] || activos[0] || {}).id || '');
    P.cc = valido(ctx.cc) ? String(ctx.cc) : (valido(P.cc) ? P.cc : porDefecto);
    P.fecha = ctx.fecha || P.fecha || P.op.hoy;

    const opt = (c) => `<option value="${c.id}" ${String(c.id) === P.cc ? 'selected' : ''}>${c.id} - ${e(c.nombre)}</option>`;
    const grupo = (l, xs) => (xs.length ? `<optgroup label="${l}">${xs.map(opt).join('')}</optgroup>` : '');
    $('tjd-cc').innerHTML = con.length
      ? grupo('Con dotación configurada', con) + grupo('Sin configurar', sin)
      : activos.map(opt).join('');
    $('tjd-fecha').value = P.fecha;
    P.abierto = true;
    $('tjd-panel').classList.add('open');
    $('tjd-panel').setAttribute('aria-hidden', 'false');
    $('tjd-scrim').classList.add('open');
    $('tjd-abrir')?.setAttribute('aria-expanded', 'true');
    $('tjd-x').focus();
    await cargarPanel();
  }

  function cerrarPanel() {
    if (!P.abierto) return;
    P.abierto = false;
    $('tjd-panel').classList.remove('open');
    $('tjd-panel').setAttribute('aria-hidden', 'true');
    $('tjd-scrim').classList.remove('open');
    $('tjd-abrir')?.setAttribute('aria-expanded', 'false');
    $('tjd-abrir')?.focus();
  }

  async function cargarPanel() {
    if (!P.cc) { $('tjd-body').innerHTML = '<div class="empty-state">No hay centros de costo activos.</div>'; return; }
    const n = ++P.pedido;  // descarta respuestas viejas si se cambia rápido de centro o fecha
    if (!P.datos) $('tjd-body').innerHTML = '<div class="empty-state">Calculando…</div>';
    try {
      const d = await api(`/api/tarja/dotacion?${new URLSearchParams({ cc: P.cc, fecha: P.fecha })}`);
      if (n !== P.pedido) return;
      P.datos = d;
      pintarPanel();
    } catch (err) {
      if (n !== P.pedido) return;
      $('tjd-chips').innerHTML = '';
      $('tjd-body').innerHTML = `<div class="empty-state is-danger-text">${e(err.message)}</div>`;
    }
  }

  /* Clasificación de las líneas del servidor, pura (para las pruebas). */
  function clasificar(d) {
    const l = d.lineas || [];
    return {
      faltantes: l.filter((x) => x.asignado < x.requerido),
      cubiertas: l.filter((x) => x.requerido > 0 && x.asignado >= x.requerido),
      fuera: l.filter((x) => x.requerido === 0 && x.asignado > 0),
    };
  }

  function pintarPanel() {
    const d = P.datos;
    const t = d.totales;
    $('tjd-sub').textContent = `${d.centro.id} - ${d.centro.nombre} · ${fCorta(d.fecha)}`;
    const nombres = (l) => (l.personas || []).map((p) => p.nombre).join(' · ');
    /* Operadores de una función (Faltantes / Cubiertas): uno por fila. Con uno solo queda la línea de siempre. */
    const listaNombres = (l) => {
      const ps = l.personas || [];
      if (!ps.length) return '';
      if (ps.length === 1) return `<div class="help muted">${e(ps[0].nombre)}</div>`;
      return `<div class="help muted dot-nombres">${ps.map((p) => `<div class="dot-nombre">${e(p.nombre)}</div>`).join('')}</div>`;
    };
    if (!d.configurada) {
      $('tjd-chips').innerHTML = t.asignado ? `<span class="chip chip-muted">${plural(t.asignado, 'persona', 'personas')} en obra</span>` : '';
      $('tjd-body').innerHTML = `<div class="empty-state">${ic('users')}<b>Sin dotación configurada</b>
        Este centro de costo todavía no tiene dotación requerida. Definila en Centros de costos › Dotación requerida para controlarla en cada cambio de turno.</div>`;
      return;
    }
    const { faltantes, cubiertas, fuera } = clasificar(d);
    $('tjd-chips').innerHTML = `<span class="chip chip-muted">Requerido ${t.requerido}</span>
      <span class="chip ${t.faltante ? 'chip-bad' : 'chip-ok'}">${t.faltante ? `Faltan ${t.faltante}` : 'Dotación completa'}</span>
      ${t.excedente ? `<span class="chip chip-warn">Excedente ${t.excedente}</span>` : ''}
      ${t.fuera_dotacion ? `<span class="chip chip-warn" title="Personas con un rol que no está en la dotación configurada">Fuera de dotación ${t.fuera_dotacion}</span>` : ''}
      ${d.sin_rol ? `<span class="chip chip-warn">${d.sin_rol} sin rol</span>` : ''}`;

    const linea = (l) => {
      const pct = l.requerido ? Math.min(100, Math.round((l.asignado / l.requerido) * 100)) : 100;
      const est = l.asignado < l.requerido ? 'is-bad' : l.asignado > l.requerido ? 'is-warn' : 'is-ok';
      const nota = l.asignado < l.requerido ? `<div class="help is-danger-text">Falta ${l.requerido - l.asignado}</div>`
        : l.asignado > l.requerido ? `<div class="help is-warning-text">${l.asignado - l.requerido} por encima</div>` : '';
      return `<div class="dot-linea" data-dot-funcion="${l.funcion_id}">
        <div class="dot-linea-top"><span>${e(l.funcion)}${l.activo ? '' : ' <span class="chip chip-warn">Dada de baja</span>'}</span>
          <span class="num muted"><b style="color:var(--text)">${l.asignado}</b> / ${l.requerido}</span></div>
        <div class="bar ${est}"><span style="width:${pct}%"></span></div>${nota}
        ${listaNombres(l)}</div>`;
    };
    const grupo = (titulo, arr, fn = linea) => (arr.length ? `<div class="dot-grupo">${titulo}</div>${arr.map(fn).join('')}` : '');
    const lineaFuera = (l) => `<div class="dot-linea" data-dot-funcion="${l.funcion_id}">
        <div class="dot-linea-top"><span>${e(l.funcion)}</span><span class="num muted"><b style="color:var(--text)">${l.asignado}</b> / —</span></div>
        <div class="help is-warning-text">Rol presente sin dotación definida</div>
        <div class="help muted">${e(nombres(l))}</div></div>`;
    const sinRol = d.sin_rol ? `<div class="dot-grupo">Sin rol asignado</div><div class="dot-linea">
        <div class="help is-warning-text">${plural(d.sin_rol, 'persona', 'personas')} sin rol elegido para el turno: no cuentan en ninguna función.
          Elegilo en Próximos movimientos (o cargá sus roles en Personal).</div>
        <div class="help muted">${e(d.sin_rol_personas.map((p) => p.nombre + (p.tiene_roles ? '' : ' (sin roles en Personal)')).join(' · '))}</div></div>` : '';

    $('tjd-body').innerHTML = (t.faltante
      ? `<div class="callout bad">${ic('alert', 'i-sm')}<div><b>Faltan ${t.faltante}</b> en ${plural(faltantes.length, 'función', 'funciones')}.</div></div>`
      : `<div class="callout ok">${ic('check', 'i-sm')}<div>Dotación cubierta: ${t.cubierto} de ${t.requerido}.</div></div>`)
      + grupo('Faltantes', faltantes)
      + grupo('Cubiertas', cubiertas)
      + grupo('Fuera de la dotación configurada', fuera, lineaFuera)
      + sinRol;
  }

  // Recalcular cuando la tarja cambia (celdas, horas, importación, rol del turno); agrupa cambios seguidos.
  document.addEventListener('tarja:cambio', () => {
    if (!P.abierto) return;
    clearTimeout(P.timer);
    P.timer = setTimeout(cargarPanel, 250);
  });

  function instalar() {
    instalarConfig();
    const b = $('tjd-abrir');
    if (b) {
      b.setAttribute('aria-expanded', 'false');
      b.addEventListener('click', () => { abrirPanel().catch((err) => toast(err.message, 'error')); });
    }
    // Al salir de la tarja, el panel se cierra.
    window.addEventListener('hashchange', () => { if (P.abierto && !/^#\/?tarja/.test(location.hash)) cerrarPanel(); });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', instalar); else instalar();
  window.ccdVista = vista;
  window.TarjaDotacion = { requerido, clasificar, abrir: () => abrirPanel(), cerrar: cerrarPanel, recargar: cargarPanel };
})();

/* Operaciones › Tarja general › «Control de extras».
 * Panel lateral de solo lectura: para el período visible de la tarja, qué operadores tienen jornadas extra cargadas,
 * agrupadas en tramos de días calendario consecutivos. La marca por día es dias[fecha].x (la misma que totaliza la
 * columna Extra). Un tramo se cierra solo cuando un día deja de ser extra: la obra y la observación no cortan, se
 * acumulan. Sin servidor: lee la grilla que la tarja ya tiene cargada (window.TarjaGrilla, tarja.js) y se recalcula con
 * 'tarja:cambio' (celdas, jornada extra) y 'tarja:grilla' (otro período). No hereda los filtros de la grilla.
 * «Exportar Excel» lo arma el servidor (GET /api/tarja/extras/excel, tarja_extras.py) con el formato del informe de OT.
 */
(() => {
  'use strict';
  const $ = (id) => document.getElementById(id);
  const e = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const ic = (n, c = '') => `<svg class="i ${c}" aria-hidden="true"><use href="#i-${n}"/></svg>`;
  const plural = (n, uno, varios) => `${n} ${n === 1 ? uno : varios}`;
  const toast = (msg, tipo = 'info') => (typeof showToast === 'function' ? showToast(e(msg), tipo) : alert(msg));
  const dm = (f) => `${f.slice(8, 10)}/${f.slice(5, 7)}`;
  const dma = (f) => `${f.slice(8, 10)}/${f.slice(5, 7)}/${f.slice(0, 4)}`;
  // Día calendario siguiente en UTC (sin corrimientos por zona horaria).
  const siguiente = (f) => new Date(Date.UTC(+f.slice(0, 4), +f.slice(5, 7) - 1, +f.slice(8, 10) + 1)).toISOString().slice(0, 10);

  const X = { abierto: false, datos: null, cc: '', q: '', timer: null };

  /* Corridas de días consecutivos marcados como extra dentro de [desde, hasta]. Pura (para las pruebas). */
  function tramosExtra(dias, desde, hasta) {
    const tramos = [];
    let actual = null;
    for (const f of Object.keys(dias || {}).filter((d) => d >= desde && d <= hasta).sort()) {
      const dia = dias[f] || {};
      if (!dia.x) { actual = null; continue; }
      if (actual && siguiente(actual.hasta) === f) { actual.hasta = f; actual.dias += 1; }
      else { actual = { desde: f, hasta: f, dias: 1, ccs: [], obs: [] }; tramos.push(actual); }
      const cc = String(dia.c ?? '').trim();
      if (cc && !actual.ccs.includes(cc)) actual.ccs.push(cc);
      const obs = String(dia.o ?? '').trim();
      if (obs && !actual.obs.includes(obs)) actual.obs.push(obs);
    }
    // Desde adentro del período no se sabe si el tramo venía de antes o sigue después: se avisa.
    tramos.forEach((t) => { t.abiertoInicio = t.desde === desde; t.abiertoFin = t.hasta === hasta; });
    return tramos;
  }

  /* Modelo del panel: una fila por operador con extras, agrupadas por centro de costo de hoy (como la grilla),
   * y dentro de cada grupo de más a menos días. ccHoy / etiquetaCC vienen de tarja.js (opcionales en las pruebas). */
  function calcular(grilla, ccHoy = (o) => (o.obra && o.obra.cc_id) ?? '', etiquetaCC = (id) => (id === '' ? 'Sin centro de costo' : String(id))) {
    const filas = [];
    for (const op of grilla.operadores || []) {
      const tramos = tramosExtra(op.dias, grilla.desde, grilla.hasta);
      if (!tramos.length) continue;
      const cc = ccHoy(op);
      filas.push({ legajo: op.legajo, nombre: op.nombre || '', cc: cc === null || cc === undefined ? '' : cc, obra: etiquetaCC(cc ?? ''),
        dias: tramos.reduce((a, t) => a + t.dias, 0), tramos });
    }
    const orden = (cc) => (cc === '' ? Infinity : Number(cc));
    filas.sort((a, b) => orden(a.cc) - orden(b.cc) || b.dias - a.dias || a.nombre.localeCompare(b.nombre, 'es'));
    return { desde: grilla.desde, hasta: grilla.hasta, filas };
  }

  function filtrar(filas) {
    const q = X.q.trim().toLowerCase();
    return filas.filter((f) => (!X.cc || f.tramos.some((t) => t.ccs.includes(X.cc)))
      && (!q || f.nombre.toLowerCase().includes(q) || String(f.legajo).toLowerCase().includes(q)));
  }

  function textoTramo(t) {
    const partes = [t.desde === t.hasta ? dm(t.desde) : `${dm(t.desde)} al ${dm(t.hasta)}`, plural(t.dias, 'día', 'días')];
    if (t.ccs.length) partes.push(t.ccs.join(', '));
    if (t.obs.length) partes.push(t.obs.join(' / '));
    return partes.join(' · ');
  }
  function avisoBorde(t) {
    if (t.abiertoInicio && t.abiertoFin) return 'Ocupa todo el período: puede seguir antes y después';
    if (t.abiertoInicio) return 'Empieza el primer día del período: puede venir de antes';
    if (t.abiertoFin) return 'Termina el último día del período: puede seguir después';
    return '';
  }

  function montarPanel() {
    if ($('tjx-panel')) return;
    const scrim = document.createElement('div');
    scrim.className = 'scrim scrim-fade';
    scrim.id = 'tjx-scrim';
    const panel = document.createElement('aside');
    panel.className = 'drawer drawer-slide';
    panel.id = 'tjx-panel';
    panel.setAttribute('role', 'dialog');
    panel.setAttribute('aria-labelledby', 'tjx-titulo');
    panel.setAttribute('aria-hidden', 'true');
    panel.innerHTML = `
      <div class="drawer-head" style="flex-direction: column; align-items: stretch">
        <div style="display:flex; justify-content:space-between; align-items:flex-start; gap:12px">
          <div><h2 id="tjx-titulo">Control de extras</h2><p id="tjx-sub">Período de la tarja</p></div>
          <button type="button" class="btn btn-ghost btn-icon" id="tjx-x" aria-label="Cerrar">${ic('x')}</button>
        </div>
        <div class="chip-row" style="margin-top:10px">
          <select class="chip-select" id="tjx-cc" aria-label="Centro de costo del tramo" style="max-width: 230px"></select>
          <input type="search" class="input input-sm" id="tjx-buscar" placeholder="Legajo o nombre" aria-label="Buscar legajo o nombre">
        </div>
        <div class="chip-row" id="tjx-chips" style="margin-top:10px"></div>
      </div>
      <div class="drawer-body" id="tjx-body"></div>
      <div class="drawer-foot">
        <button type="button" class="btn" id="tjx-xlsx" title="Excel con el formato del informe de OT: una fila por tramo, con los filtros del panel">${ic('download', 'i-sm')}Exportar Excel</button>
        <button type="button" class="btn btn-primary" id="tjx-cerrar">Cerrar</button>
      </div>`;
    document.body.append(scrim, panel);
    scrim.addEventListener('click', cerrarPanel);
    $('tjx-x').addEventListener('click', cerrarPanel);
    $('tjx-cerrar').addEventListener('click', cerrarPanel);
    $('tjx-cc').addEventListener('change', (ev) => { X.cc = ev.target.value; pintarPanel(); });
    $('tjx-buscar').addEventListener('input', (ev) => { X.q = ev.target.value; pintarPanel(); });
    $('tjx-xlsx').addEventListener('click', () => { exportar().catch((err) => toast(err.message, 'error')); });
    document.addEventListener('keydown', (ev) => {
      if (ev.key === 'Escape' && X.abierto && !(window.SMG && SMG.menuActual && SMG.menuActual())) { ev.stopPropagation(); cerrarPanel(); }
    }, true);
  }

  function abrirPanel() {
    montarPanel();
    X.abierto = true;
    $('tjx-panel').classList.add('open');
    $('tjx-panel').setAttribute('aria-hidden', 'false');
    $('tjx-scrim').classList.add('open');
    $('tjx-abrir')?.setAttribute('aria-expanded', 'true');
    $('tjx-x').focus();
    cargarPanel();
  }

  function cerrarPanel() {
    if (!X.abierto) return;
    X.abierto = false;
    $('tjx-panel').classList.remove('open');
    $('tjx-panel').setAttribute('aria-hidden', 'true');
    $('tjx-scrim').classList.remove('open');
    $('tjx-abrir')?.setAttribute('aria-expanded', 'false');
    $('tjx-abrir')?.focus();
  }

  function cargarPanel() {
    const t = typeof window.TarjaGrilla === 'function' ? window.TarjaGrilla() : null;
    if (!t) {
      X.datos = null;
      $('tjx-sub').textContent = 'Período de la tarja';
      $('tjx-chips').innerHTML = '';
      $('tjx-body').innerHTML = '<div class="empty-state">La grilla todavía se está cargando.</div>';
      return;
    }
    X.datos = calcular(t.grilla, t.ccHoy, t.etiquetaCC);
    $('tjx-sub').textContent = `${dma(X.datos.desde)} al ${dma(X.datos.hasta)}`;
    const ccs = [...new Set(X.datos.filas.flatMap((f) => f.tramos.flatMap((tr) => tr.ccs)))]
      .sort((a, b) => (Number(a) || Infinity) - (Number(b) || Infinity) || a.localeCompare(b));
    if (X.cc && !ccs.includes(X.cc)) X.cc = '';
    $('tjx-cc').innerHTML = `<option value="">Todos los centros de costo</option>`
      + ccs.map((c) => `<option value="${e(c)}" ${c === X.cc ? 'selected' : ''}>${e(/^\d+$/.test(c) ? t.etiquetaCC(c) : c)}</option>`).join('');
    $('tjx-cc').classList.toggle('on', !!X.cc);
    pintarPanel();
  }

  function pintarPanel() {
    if (!X.datos) return;
    $('tjx-cc').classList.toggle('on', !!X.cc);
    const filas = filtrar(X.datos.filas);
    const dias = filas.reduce((a, f) => a + f.dias, 0);
    const tramos = filas.reduce((a, f) => a + f.tramos.length, 0);
    $('tjx-chips').innerHTML = `<span class="chip chip-muted">${plural(filas.length, 'operador', 'operadores')}</span>
      <span class="chip chip-warn">${plural(dias, 'día extra', 'días extra')}</span>
      <span class="chip chip-muted">${plural(tramos, 'tramo', 'tramos')}</span>`;
    $('tjx-xlsx').disabled = !filas.length;
    if (!filas.length) {
      $('tjx-body').innerHTML = `<div class="callout">${X.datos.filas.length ? 'Ningún operador con jornadas extra coincide con el filtro.' : 'Sin jornadas extra cargadas en el período.'}</div>`;
      return;
    }
    let grupo = null;
    let html = '';
    for (const f of filas) {
      if (f.obra !== grupo) { grupo = f.obra; html += `<div class="dot-grupo">${e(grupo)}</div>`; }
      html += `<div class="dot-linea">
        <div class="dot-linea-top"><span>${e(f.legajo)} · ${e(f.nombre)}</span><span class="num muted">${plural(f.dias, 'día', 'días')}</span></div>
        <div class="help muted dot-nombres">${f.tramos.map((t) => {
          const borde = avisoBorde(t);
          return `<div class="dot-nombre">${e(textoTramo(t))}${borde ? ` <span class="chip chip-warn" title="${e(borde)}">Borde del período</span>` : ''}</div>`;
        }).join('')}</div></div>`;
    }
    $('tjx-body').innerHTML = html;
  }

  /* Excel con el formato del informe de OT (tarja_extras.py): lo arma el servidor con el mismo período y los mismos
   * filtros del panel (centro de costo del tramo y búsqueda). */
  async function exportar() {
    if (!X.datos) return;
    const b = $('tjx-xlsx');
    b.disabled = true;
    try {
      const qs = new URLSearchParams({ desde: X.datos.desde, hasta: X.datos.hasta });
      if (X.cc) qs.set('cc', X.cc);
      if (X.q.trim()) qs.set('q', X.q.trim());
      let res;
      try { res = await fetch(`/api/tarja/extras/excel?${qs}`, { credentials: 'same-origin' }); } catch (err) { throw new Error('No se pudo conectar con el servidor.'); }
      if (!res.ok) {
        let d = null;
        try { d = (await res.json()).detail; } catch (err) { d = null; }
        throw new Error(typeof d === 'string' ? d : `Error ${res.status} del servidor.`);
      }
      const nombre = ((res.headers.get('Content-Disposition') || '').match(/filename="([^"]+)"/) || [])[1]
        || `EXTRAS-${X.datos.desde}-${X.datos.hasta}.xlsx`;
      const a = document.createElement('a');
      a.href = URL.createObjectURL(await res.blob());
      a.download = nombre;
      document.body.appendChild(a); a.click(); a.remove();
      setTimeout(() => URL.revokeObjectURL(a.href), 2000);
    } finally { b.disabled = false; }
  }

  // La grilla se actualiza en el lugar antes de estos eventos; se agrupan cambios seguidos.
  const recargar = () => { if (!X.abierto) return; clearTimeout(X.timer); X.timer = setTimeout(cargarPanel, 150); };
  document.addEventListener('tarja:cambio', recargar);
  document.addEventListener('tarja:grilla', recargar);

  function instalar() {
    const b = $('tjx-abrir');
    if (!b) return;
    b.setAttribute('aria-expanded', 'false');
    b.addEventListener('click', abrirPanel);
    window.addEventListener('hashchange', () => { if (X.abierto && !/^#\/?tarja/.test(location.hash)) cerrarPanel(); });
  }

  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', instalar); else instalar();
  window.TarjaExtras = { tramosExtra, calcular, abrir: abrirPanel, cerrar: cerrarPanel, recargar: cargarPanel };
})();
