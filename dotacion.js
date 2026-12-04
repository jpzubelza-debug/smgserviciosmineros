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
