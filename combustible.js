/* Operaciones › Combustible.
 * Entregas del cliente (litros) contra el gasoil de los partes diarios, cierre del período con la liquidación del cliente,
 * arrastre del tanque y descuento en el acta de medición. Los valores guardados los calcula el servidor (combustible.py);
 * acá solo se anticipa la liquidación mientras se escribe.
 * URL: #combustible o #combustible?cc=209&desde=2026-11-01&hasta=2026-11-30
 */
(() => {
  'use strict';
  const API = '/api/combustible';
  const PREF = 'op.combustible.cc';
  const S = { op: null, cc: '', desde: '', hasta: '', preset: '', v: null, asc: true, edit: null, form: null, editDesc: false, seq: 0, ocupado: false };

  // ---------------------------------------------------------------- utilidades
  const $ = (id) => document.getElementById(id);
  const e = (v) => String(v ?? '').replace(/[&<>"']/g, (c) => ({ '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;', "'": '&#39;' }[c]));
  const ic = (n, c = '') => `<svg class="i ${c}" aria-hidden="true"><use href="#i-${n}"/></svg>`;
  const puede = (accion) => opPuede('combustible', accion);
  const toast = (msg, tipo = 'info') => showToast(e(msg), tipo);
  const nf = (v, d) => Number(v).toLocaleString('es-AR', { minimumFractionDigits: d, maximumFractionDigits: d });
  const lt = (v) => `${Number(v) < 0 ? '−' : ''}${nf(Math.abs(v), 0)}`;
  const usd = (v) => `${Number(v) < 0 ? '−' : ''}${nf(Math.abs(v), 2)}`;
  const uso = (v) => Number(v).toLocaleString('es-AR', { maximumFractionDigits: 1 });
  const fF = (iso) => (iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(0, 4)}` : '');
  const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  const diaAntes = (f) => { const d = new Date(`${f}T12:00:00`); d.setDate(d.getDate() - 1); return iso(d); };
  const red = (v, d) => Math.round((Number(v) + Number.EPSILON) * 10 ** d) / 10 ** d;
  const callout = (tipo, html) => `<div class="callout ${tipo}">${ic(tipo === 'info' || tipo === 'ok' ? 'info' : 'alert')}<div>${html}</div></div>`;
  const chip = (tipo, t) => `<span class="chip chip-${tipo}">${e(t)}</span>`;
  const mon = () => e(S.v.moneda);
  const abierto = () => !!S.v.periodo && S.v.periodo.estado === 'abierto';
  const cerrado = () => !!S.v.periodo && S.v.periodo.estado === 'cerrado';
  const centro = () => S.op.centros.find((c) => String(c.id) === String(S.cc));

  async function api(url, metodo = 'GET', cuerpo) {
    const op = { method: metodo, headers: {} };
    if (cuerpo !== undefined) { op.headers['Content-Type'] = 'application/json'; op.body = JSON.stringify(cuerpo); }
    let res;
    try { res = await fetch(url, op); } catch (err) { throw new Error('No se pudo conectar con el servidor.'); }
    const data = await res.json().catch(() => null);
    if (!res.ok) {
      const d = data && data.detail;
      const t = typeof d === 'string' ? d : `Error ${res.status} del servidor.`;
      throw new Error(t.charAt(0).toUpperCase() + t.slice(1));
    }
    return data;
  }
  // Escritura + recarga. Devuelve si salió bien (si falla, lo que el usuario estaba escribiendo queda como está).
  async function guardar(fn, okMsg) {
    if (S.ocupado) return false;
    S.ocupado = true;
    try { await fn(); } catch (err) { toast(err.message, 'error'); return false; } finally { S.ocupado = false; }
    S.edit = null; S.form = null; S.editDesc = false;
    if (okMsg) toast(okMsg, 'success');
    await cargar(true);
    return true;
  }

  // ---------------------------------------------------------------- período
  function rango(p) {
    const h = new Date();
    const d = new Date(h);
    if (p === 'hoy') return [iso(h), iso(h)];
    if (p === '7d') { d.setDate(d.getDate() - 6); return [iso(d), iso(h)]; }
    if (p === '30d') { d.setDate(d.getDate() - 29); return [iso(d), iso(h)]; }
    const m = p === 'mes_ant' ? -1 : 0; // el mes entero, para que coincida con el período
    return [iso(new Date(h.getFullYear(), h.getMonth() + m, 1)), iso(new Date(h.getFullYear(), h.getMonth() + m + 1, 0))];
  }
  const PRESETS = [['hoy', 'Hoy'], ['7d', '7 días'], ['30d', '30 días'], ['mes', 'Mes actual'], ['mes_ant', 'Mes anterior']];
  const presetDe = (desde, hasta) => (PRESETS.find(([p]) => rango(p)[0] === desde && rango(p)[1] === hasta) || ['custom'])[0];

  // Al entrar: el período más viejo ya terminado y sin cerrar; si no, el que incluye hoy; si no, el último; si no, el mes.
  function periodoInicial() {
    const c = centro();
    const ps = (c && c.periodos) || [];
    const hoy = S.op.hoy;
    const p = [...ps].reverse().find((x) => x.estado === 'abierto' && x.hasta < hoy) || ps.find((x) => x.desde <= hoy && x.hasta >= hoy) || ps[0];
    return p ? [p.desde, p.hasta] : rango('mes');
  }
  function irA(desde, hasta) {
    S.desde = desde; S.hasta = hasta; S.preset = presetDe(desde, hasta);
    S.edit = null; S.form = null; S.editDesc = false;
    history.replaceState(null, '', `#combustible?cc=${S.cc}&desde=${desde}&hasta=${hasta}`);
    return cargar();
  }
  const hayCambios = () => !!(S.form || S.edit || S.editDesc);
  async function salirDeEdicion() {
    return !hayCambios() || SMG.confirmar('Cambios sin guardar', 'Hay datos cargados sin guardar en esta pantalla. ¿Descartarlos?', { ok: 'Descartar', peligro: true });
  }

  async function cargar(conOpciones = false) {
    const turno = ++S.seq;
    try {
      const [op, v] = await Promise.all([
        conOpciones ? api(`${API}/opciones`) : S.op,
        api(`${API}/periodo?cc=${encodeURIComponent(S.cc)}&desde=${S.desde}&hasta=${S.hasta}`),
      ]);
      if (turno !== S.seq) return;
      S.op = op; S.v = v;
      render();
    } catch (err) {
      if (turno !== S.seq) return;
      S.v = null;
      $('cb-cuerpo').innerHTML = callout('bad', e(err.message));
      pintarFiltros();
    }
  }

  // ================================================================= ESTRUCTURA
  const root = () => $('cb-root');
  function armar() {
    root().innerHTML = `<div class="page-head"><div><h1>Combustible</h1>
        <p class="page-sub">Combustible provisto por el cliente, consumo según partes diarios y cierre valorizado con arrastre</p></div>
        <div class="head-actions" id="cb-acciones"></div></div>
      <section class="card" aria-label="Filtros"><div class="toolbar" id="cb-filtros"></div></section>
      <div class="stack" id="cb-cuerpo"></div>`;
    root().addEventListener('click', alClic);
    root().addEventListener('change', alCambiar);
    root().addEventListener('input', alEscribir);
    root().addEventListener('keydown', (ev) => {
      if (!ev.target.closest('tr.is-editing')) return;
      if (ev.key === 'Enter') { ev.preventDefault(); acciones.guardarFila(); }
      if (ev.key === 'Escape') { S.edit = null; render(); }
    });
  }

  function pintarFiltros() {
    const c = centro();
    const ps = c.periodos;
    const actual = ps.find((p) => p.desde === S.desde && p.hasta === S.hasta);
    const estado = !S.v ? '' : cerrado() ? chip('ok', 'Cerrado · valorizado') : abierto() ? chip('warn', 'Abierto · sin valorizar') : chip('muted', 'Sin período');
    $('cb-filtros').innerHTML = `
      <select class="chip-select on" id="cb-cc" aria-label="Centro de costos">${S.op.centros.map((x) => `<option value="${x.id}" ${x.id === c.id ? 'selected' : ''}>${e(`${x.id} - ${x.nombre}`)}</option>`).join('')}</select>
      <span class="muted" title="Cliente">${e(c.cliente || 'Sin cliente')}</span>
      <div class="seg" role="group" aria-label="Período">${PRESETS.concat([['custom', 'Personalizado']]).map(([p, t]) => `<button type="button" data-cb-preset="${p}" aria-pressed="${p === S.preset}">${t}</button>`).join('')}</div>
      <span class="range"><input type="date" class="input input-sm" id="cb-desde" aria-label="Desde" value="${S.desde}">–<input type="date" class="input input-sm" id="cb-hasta" aria-label="Hasta" value="${S.hasta}"></span>
      ${ps.length ? `<select class="chip-select ${actual ? 'on' : ''}" id="cb-periodo" aria-label="Períodos cargados"><option value="">Períodos cargados</option>${ps.map((p) => `<option value="${p.desde}|${p.hasta}" ${p === actual ? 'selected' : ''}>${fF(p.desde)} al ${fF(p.hasta)} · ${p.estado}</option>`).join('')}</select>` : ''}
      <span class="spacer"></span><span id="cb-estado">${estado}</span>`;
    $('cb-acciones').innerHTML = S.v ? `${abierto() && puede('cargar') && S.v.periodo.siguiente === null && !S.v.entregas.length ? `<button type="button" class="btn btn-ghost" data-cb="eliminarPeriodo">${ic('trash')}Eliminar período</button>` : ''}
      <a class="btn" href="${API}/excel?cc=${S.cc}&desde=${S.desde}&hasta=${S.hasta}">${ic('download')}Exportar Excel</a>` : '';
  }

  const bloque = (n, titulo, acc, cuerpo, pie = '') => `<section class="card" id="cb-b${n}"><div class="card-head"><h2 class="card-title"><span class="cb-n">${n}</span>${titulo}</h2><span class="head-actions">${acc}</span></div>${cuerpo}${pie ? `<div class="card-body">${pie}</div>` : ''}</section>`;

  function render() {
    pintarFiltros();
    const v = S.v;
    const avisos = v.avisos.map((a) => callout('warn', e(a))).join('');
    $('cb-cuerpo').innerHTML = `${avisos}${v.periodo ? '' : avisoSinPeriodo()}${bEntregas()}${bEgresos()}${v.periodo ? bCierre() + bConciliacion() + bActa() : ''}${bEquipos()}`;
    if (S.form) calcularCierre();
  }

  function avisoSinPeriodo() {
    const a = S.v.abrir;
    const links = a.superpuestos.map((p) => `<button type="button" class="btn-link" data-cb-ir="${p.desde}|${p.hasta}">${fF(p.desde)} al ${fF(p.hasta)} (${p.estado})</button>`).join(' · ');
    const abrir = puede('cargar') ? `<button type="button" class="btn btn-sm btn-primary" data-cb="abrir">Abrir período ${fF(a.desde)} al ${fF(a.hasta)}</button>` : '';
    const txt = a.superpuestos.length ? `Las fechas elegidas no son un período: se ven entregas y consumo, sin saldo ni cierre. Períodos en estas fechas: ${links}.`
      : a.primero ? 'La obra todavía no tiene períodos de combustible. Elija las fechas del primero (normalmente el mes) y ábralo para cargar entregas.'
        : 'No hay un período abierto en estas fechas. Los períodos son corridos: el próximo sigue al último cargado.';
    return callout('info', `${txt}${abrir && !a.superpuestos.length ? `<div style="margin-top:8px">${abrir}</div>` : ''}`);
  }

  // ================================================================= 1 · ENTREGAS
  const filaEdicion = (d) => `<tr class="is-editing"><td><input type="date" class="input" id="cb-e-fecha" aria-label="Fecha" value="${e(d.fecha)}" min="${S.desde}" max="${S.hasta}"></td>
      <td><input class="input" id="cb-e-remito" aria-label="Remito" maxlength="60" value="${e(d.remito)}" placeholder="N.º de remito"></td>
      <td><input class="input" id="cb-e-obs" aria-label="Observaciones" maxlength="500" value="${e(d.observaciones)}" placeholder="Opcional"></td>
      <td class="num"><input type="number" class="input num" id="cb-e-litros" aria-label="Litros" min="0" step="any" value="${e(d.litros)}"></td>
      <td class="center"><button type="button" class="btn btn-ghost btn-icon btn-sm" data-cb="guardarFila" title="Guardar" aria-label="Guardar">${ic('check')}</button><button type="button" class="btn btn-ghost btn-icon btn-sm" data-cb="cancelarFila" title="Cancelar" aria-label="Cancelar">${ic('x')}</button></td></tr>`;

  function bEntregas() {
    const v = S.v;
    const p = v.periodo;
    const t = v.totales;
    const edita = abierto() && puede('cargar');
    const boton = (cb, id, icono, titulo) => `<button type="button" class="btn btn-ghost btn-icon btn-sm" data-cb="${cb}" data-id="${id}" title="${titulo}" aria-label="${titulo}">${ic(icono, 'i-sm')}</button>`;
    let arrastre = '';
    if (p) {
      const txt = p.es_primero ? 'Saldo inicial · lo que había en el tanque al empezar' : `Arrastre del período anterior · saldo en tanque al ${fF(diaAntes(p.desde))}`;
      const editando = S.edit && S.edit.tipo === 'saldo';
      arrastre = `<tr class="cb-arrastre ${editando ? 'is-editing' : ''}"><td>${fF(p.desde)}</td><td>—</td><td>${txt} ${p.arrastre_provisorio ? chip('warn', 'provisorio: el anterior sigue abierto') : ''}</td>
        <td class="num">${editando ? `<input type="number" class="input num" id="cb-e-saldo" aria-label="Saldo inicial en litros" min="0" step="any" value="${t.saldo_inicial}">` : lt(t.saldo_inicial)}</td>
        <td class="center">${editando ? `${boton('guardarFila', '', 'check', 'Guardar')}${boton('cancelarFila', '', 'x', 'Cancelar')}` : p.es_primero && edita ? boton('editarSaldo', '', 'pencil', 'Editar saldo inicial') : ''}</td></tr>`;
    }
    const filas = v.entregas.map((x) => (S.edit && S.edit.id === x.id ? filaEdicion(x) : `<tr><td>${fF(x.fecha)}</td><td class="mono">${e(x.remito || '—')}</td><td title="${e(x.observaciones || '')}">${e(x.observaciones || '')}</td><td class="num">${lt(x.litros)}</td>
      <td class="center">${edita ? boton('editar', x.id, 'pencil', 'Editar entrega') + boton('eliminar', x.id, 'trash', 'Eliminar entrega') : ''}</td></tr>`)).join('');
    const nueva = S.edit && S.edit.tipo === 'nueva' ? filaEdicion(S.edit.datos) : '';
    const vacio = !filas && !nueva ? `<tr><td colspan="5" class="empty-cell">Sin entregas cargadas en estas fechas.</td></tr>` : '';
    return bloque(1, 'Entregas del cliente · ingresos',
      `<span class="muted">Solo litros: el precio se carga al cierre</span>${edita ? `<button type="button" class="btn btn-sm" data-cb="agregar">${ic('plus', 'i-sm')}Agregar entrega</button>` : ''}`,
      `<div class="table-wrap is-auto" data-sin-limite style="margin-top:12px"><table class="tbl tbl-static" data-sin-anchos><colgroup><col style="width:150px"><col style="width:200px"><col><col style="width:140px"><col style="width:92px"></colgroup>
      <thead><tr><th>Fecha</th><th>Remito</th><th>Observaciones</th><th class="num">Litros</th><th><span class="sr-only">Acciones</span></th></tr></thead>
      <tbody>${arrastre}${filas}${nueva}${vacio}</tbody>
      <tfoot class="cb-pie"><tr><td colspan="3">Entregado según remitos</td><td class="num" id="cb-t-entregado">${lt(t.entregado)} l</td><td></td></tr>
      ${p ? `<tr><td colspan="3">Disponible <span class="muted">(arrastre + entregas)</span></td><td class="num" id="cb-t-disponible">${lt(t.disponible)} l</td><td></td></tr>` : ''}</tfoot></table></div>`);
  }

  // ================================================================= 2 · EGRESOS
  function bEgresos() {
    const v = S.v;
    const filas = S.asc ? v.egresos : [...v.egresos].reverse();
    const sin = v.partes_sin_gasoil ? ` · ${v.partes_sin_gasoil} sin gasoil, no se listan` : '';
    const km = v.egresos.filter((x) => x.unidad === 'km').reduce((a, x) => a + x.uso, 0);
    const hs = v.egresos.filter((x) => x.unidad === 'hs').reduce((a, x) => a + x.uso, 0);
    return bloque(2, 'Egresos según partes diarios',
      `<span class="muted">Lectura automática</span><button type="button" class="btn btn-sm" data-cb="orden" aria-label="Orden por fecha: ${S.asc ? 'ascendente' : 'descendente'}">Fecha ${S.asc ? '↑' : '↓'}</button>`,
      `<div class="table-wrap cb-scroll" style="margin-top:12px"><table class="tbl tbl-static" data-sin-anchos><colgroup><col style="width:110px"><col style="width:84px"><col><col style="width:110px"><col style="width:90px"><col><col style="width:200px"><col style="width:110px"></colgroup>
      <thead><tr><th>Fecha</th><th>CI</th><th>Equipo</th><th>N.º parte</th><th>Legajo</th><th>Maquinista</th><th class="num">Hs o km</th><th class="num">Gasoil (l)</th></tr></thead>
      <tbody>${filas.map((x) => `<tr><td>${fF(x.fecha)}</td><td class="mono"><b>${e(x.ci)}</b></td><td title="${e(x.equipo)}">${e(x.equipo)}</td><td class="mono">${e(x.nro_parte)}</td><td class="mono">${e(x.legajo)}</td><td title="${e(x.maquinista)}">${e(x.maquinista)}</td><td class="num">${uso(x.uso)} ${x.unidad}</td><td class="num">${lt(x.litros)}</td></tr>`).join('')
      || `<tr><td colspan="8" class="empty-cell">No hay partes con gasoil de este centro de costos en estas fechas.</td></tr>`}</tbody>
      <tfoot><tr><td colspan="6">Total consumido <span class="muted">· ${v.egresos.length} partes${sin}</span></td><td class="num" title="Horas y km de los partes listados">${[hs ? `${uso(hs)} hs` : '', km ? `${uso(km)} km` : ''].filter(Boolean).join(' · ')}</td><td class="num" id="cb-t-consumido">${lt(v.totales.consumido)} l</td></tr></tfoot></table></div>`);
  }

  // ================================================================= 3 · CIERRE
  // S.form solo existe mientras se carga la liquidación; con el período abierto y sin form, todo está deshabilitado.
  const datosCierre = () => S.form || { modo: S.v.periodo.modo_liquidacion || 'precio', litros: S.v.periodo.litros_liquidados ?? '', precio: S.v.periodo.precio_litro ?? '', total: S.v.periodo.total_liquidado ?? '', obs: S.v.periodo.observacion_cierre || '' };
  function valoresCierre(d) {
    const litros = red(Number(d.litros) || 0, 2);
    const precio = d.modo === 'precio' ? red(d.precio || 0, 4) : litros ? red((Number(d.total) || 0) / litros, 4) : 0;
    const total = d.modo === 'total' ? red(d.total || 0, 2) : red(litros * precio, 2);
    return { litros, precio, total, dif: red(litros - S.v.totales.entregado, 2) };
  }

  function bCierre() {
    const p = S.v.periodo;
    const d = datosCierre();
    const off = S.form ? '' : 'disabled';
    const ver = S.form || cerrado();
    const porPrecio = d.modo === 'precio';
    const anteriorAbierto = abierto() && p.anterior && p.anterior.estado === 'abierto';
    const campo = (id, etq, informado, valor, paso, ayuda) => `<div class="cb-caja ${informado ? '' : 'calc'}"><label ${informado ? `for="cb-c-${id}"` : ''}>${etq} ${chip(informado ? 'accent' : 'muted', informado ? 'informado' : 'calculado')}</label>
      ${informado ? `<input type="number" class="input num" id="cb-c-${id}" data-cb-c="${id}" min="0" step="${paso}" value="${e(ver ? valor : '')}" ${off}>` : `<div class="cb-valor" id="cb-c-${id}">—</div>`}<span class="muted">${ayuda}</span></div>`;
    const modo = `<span class="muted">El cliente informa</span><div class="seg" role="group" aria-label="El cliente informa">${[['precio', 'Precio por litro'], ['total', 'Total consumido']].map(([k, t]) => `<button type="button" data-cb-modo="${k}" aria-pressed="${k === d.modo}" ${off}>${t}</button>`).join('')}</div>`;
    const botones = S.form ? `<button type="button" class="btn" data-cb="cancelarCierre">Cancelar</button><button type="button" class="btn btn-primary" data-cb="cerrar">Cerrar período</button>`
      : abierto() && puede('cerrar') ? `<button type="button" class="btn btn-primary" data-cb="cargarLiquidacion" ${anteriorAbierto ? 'disabled title="Primero cierre el período anterior"' : ''}>Cargar liquidación</button>`
        : cerrado() && puede('cerrar') ? '<button type="button" class="btn" data-cb="reabrir">Reabrir período</button>' : '';
    let nota;
    if (S.form) nota = '<div id="cb-c-nota"></div>';
    else if (anteriorAbierto) nota = callout('warn', `Primero hay que cerrar el período anterior: <button type="button" class="btn-link" data-cb-ir="${p.anterior.desde}|${p.anterior.hasta}">${fF(p.anterior.desde)} al ${fF(p.anterior.hasta)}</button>.`);
    else if (abierto()) nota = callout('info', 'El período está <b>abierto</b>: se acumulan litros sin valorizar. Cuando el cliente pase el precio por litro o el total, use «Cargar liquidación».');
    else nota = '<div id="cb-c-nota"></div>';
    const html = bloque(3, 'Cierre del período', modo, `<div class="card-body">
      <div class="cb-cierre">
        <div class="cb-caja calc"><label>Litros según tus remitos</label><div class="cb-valor" id="cb-c-remitos">${lt(S.v.totales.entregado)} l</div><span class="muted">Automático</span></div>
        <div class="cb-caja"><label for="cb-c-litros">Litros liquidados por el cliente</label><input type="number" class="input num" id="cb-c-litros" data-cb-c="litros" min="0" step="any" value="${e(ver ? d.litros : '')}" ${off}><span class="muted">Según su liquidación</span></div>
        ${campo('precio', 'Precio por litro', porPrecio, d.precio, '0.0001', porPrecio ? `${mon()} por litro` : 'Total ÷ litros liquidados')}
        ${campo('total', 'Total liquidado', !porPrecio, d.total, '0.01', porPrecio ? `Litros × precio, en ${mon()}` : `${mon()} que descuenta el cliente`)}
        <div class="cb-caja calc"><label>Control de litros</label><div class="cb-valor" id="cb-c-control">—</div><span class="muted" id="cb-c-control-d">Liquidados − remitos</span></div>
      </div>
      <label class="field" style="margin:16px 0"><span>Observación del cierre <span id="cb-c-obs-chip">${chip('muted', 'opcional')}</span></span>
        <textarea class="textarea" id="cb-c-obs" data-cb-c="obs" rows="2" maxlength="2000" ${off} placeholder="Ej.: se liquidan 200 l de más respecto de los remitos. Reclamado al cliente.">${e(ver ? d.obs : '')}</textarea></label>
      ${nota}<div class="head-actions" style="justify-content:flex-end">${cerrado() ? `<span class="muted">Cerrado por ${e(p.cerrado_por)} el ${e(SMG.fmtDiaHora(p.cerrado_at))}</span>` : ''}${botones}</div></div>`);
    if (ver) setTimeout(calcularCierre, 0);
    return html;
  }

  // Actualiza solo lo calculado, sin redibujar los campos que se están escribiendo.
  function calcularCierre() {
    if (!$('cb-c-control') || !S.v || !S.v.periodo || !(S.form || cerrado())) return;
    const d = datosCierre();
    const x = valoresCierre(d);
    if (d.modo === 'precio') $('cb-c-total').textContent = x.litros && x.precio ? usd(x.total) : '—';
    else $('cb-c-precio').textContent = x.litros && x.total ? nf(x.precio, 4) : '—';
    const c = $('cb-c-control');
    const hay = x.litros > 0;
    c.textContent = hay ? `${x.dif > 0 ? '+' : ''}${lt(x.dif)} l` : '—';
    c.className = `cb-valor ${hay ? (x.dif ? 'mal' : 'bien') : ''}`;
    $('cb-c-control-d').textContent = !hay ? 'Liquidados − remitos' : x.dif ? 'No coincide: requiere observación' : 'Coincide con tus remitos';
    const obs = String(d.obs || '').trim();
    $('cb-c-obs-chip').innerHTML = hay && x.dif ? (obs ? chip('ok', 'registrada') : chip('warn', 'obligatoria')) : chip('muted', 'opcional');
    const nota = $('cb-c-nota');
    if (!nota) return;
    const dif = `El cliente liquida <b>${lt(x.litros)} l</b> y tus remitos suman <b>${lt(S.v.totales.entregado)} l</b>: diferencia de <b>${lt(Math.abs(x.dif))} l</b> (<b>${usd(red(Math.abs(x.dif) * x.precio, 2))} ${mon()}</b>).`;
    if (!hay) nota.innerHTML = '';
    else if (!x.dif) nota.innerHTML = x.precio ? callout('ok', `Los <b>${lt(x.litros)} l</b> liquidados coinciden con tus remitos, a <b>${nf(x.precio, 4)} ${mon()}/l</b>.`) : '';
    else if (!obs) nota.innerHTML = callout('bad', `${dif} Se puede cerrar igual, dejando la observación.`);
    else nota.innerHTML = callout('warn', `${dif} ${cerrado() ? 'Cerrado con la observación registrada.' : ''}`);
  }

  // ================================================================= 4 · CONCILIACIÓN
  function bConciliacion() {
    const v = S.v;
    const p = v.periodo;
    const t = v.totales;
    const val = (litros) => (cerrado() ? `${usd(red(litros * p.precio_litro, 2))} ${mon()}` : 'pendiente de valorizar');
    const kpi = (id, l, valor, sub, clase = '') => `<div class="card kpi ${clase}"><span class="kpi-label">${l}</span><span class="kpi-value" id="cb-k-${id}">${valor}</span><span class="kpi-sub">${sub}</span></div>`;
    const neg = t.saldo_final < 0;
    const sig = fF(p.hasta);
    const nota = neg ? callout('bad', `El consumo supera lo disponible en <b>${lt(Math.abs(t.saldo_final))} l</b>: falta cargar una entrega o hay partes con el gasoil mal cargado.`)
      : callout('info', `Quedan <b>${lt(t.saldo_final)} l</b> en el tanque al ${sig} (${lt(t.saldo_inicial)} de arrastre + ${lt(t.entregado)} entregados − ${lt(t.consumido)} consumidos). Pasan al período siguiente como arrastre.`);
    return bloque(4, 'Conciliación y arrastre', '<span class="muted">Tanque de obra</span>', `<div class="card-body"><div class="kpis kpis-tight" style="margin-bottom:16px">
      ${kpi('inicial', 'Arrastre anterior', `${lt(t.saldo_inicial)}<small>l</small>`, p.es_primero ? 'saldo inicial' : `saldo al ${fF(diaAntes(p.desde))}`)}
      ${kpi('entregado', 'Entregado', `${lt(t.entregado)}<small>l</small>`, val(t.entregado))}
      ${kpi('consumido', 'Consumido (partes)', `${lt(t.consumido)}<small>l</small>`, val(t.consumido))}
      ${kpi('saldo', 'Saldo final', `${lt(t.saldo_final)}<small>l</small>`, t.disponible > 0 ? `${nf((t.saldo_final / t.disponible) * 100, 1)} % de lo disponible` : 'arrastre al siguiente', neg ? 'is-danger' : 'cb-ok')}
      ${kpi('valorizado', 'Saldo valorizado', cerrado() ? `${usd(red(t.saldo_final * p.precio_litro, 2))}` : '—', cerrado() ? `${mon()} a ${nf(p.precio_litro, 4)} por litro` : 'pendiente de valorizar', cerrado() ? '' : 'is-muted')}
      ${kpi('lh', 'Consumo general', t.consumo_lh === null ? '—' : `${nf(t.consumo_lh, 2)}<small>l/h</small>`, t.consumo_lh === null ? 'sin equipos que midan horas' : `${lt(t.litros_hs)} l ÷ ${uso(t.horas)} hs`)}
      </div>${nota}</div>`);
  }

  // ================================================================= 5 · ACTA
  function bActa() {
    const v = S.v;
    const a = v.acta;
    const t = v.totales;
    const linkActa = (id, txt) => (opTienePanel('actas_medicion') ? `<a class="kpi-link" href="#actas?acta=${id}">${e(txt)}</a>` : e(txt));
    const edita = cerrado() && puede('cerrar');
    const libres = a.candidatas.filter((x) => x.imputable);
    // Elegir el acta a mano: solo si no se imputó sola.
    const elegir = edita && !a.imputada && libres.length ? `<div class="head-actions" style="margin-top:8px"><select class="select" id="cb-a-acta" style="width:auto" aria-label="Acta que recibe el descuento">${libres.map((x) => `<option value="${x.id}">Acta N.º ${x.numero} · ${e(x.orden_compra)} · ${fF(x.desde)} al ${fF(x.hasta)}${x.exacta ? '' : ' (otras fechas)'}</option>`).join('')}</select>
      <button type="button" class="btn btn-sm btn-primary" data-cb="imputar">Imputar el descuento</button></div>` : '';
    if (!a.acta) {
      let txt = 'Todavía no hay un acta de medición de esta obra en estas fechas. Cuando se cree una con las mismas fechas, el descuento baja solo.';
      if (a.candidatas.some((x) => x.exacta)) txt = `Hay ${a.candidatas.filter((x) => x.exacta).length} actas con las mismas fechas: ${cerrado() ? 'elija a cuál va el descuento' : 'al cerrar habrá que elegir a cuál va el descuento'}. No se prorratea.`;
      else if (a.candidatas.length) txt = `Hay actas en estas fechas, pero con otro período (${a.candidatas.map((x) => `N.º ${x.numero}: ${fF(x.desde)} al ${fF(x.hasta)}`).join('; ')}), así que el descuento no baja solo.`;
      return bloque(5, 'Impacto en el acta de medición', '', `<div class="card-body">${callout(a.candidatas.length ? 'warn' : 'info', `${txt}${cerrado() ? ` Descuento pendiente de imputar: <b>${usd(v.periodo.total_liquidado)} ${mon()}</b>.` : ''}${elegir}`)}</div>`);
    }
    const ac = a.acta;
    const fila = (cls, lbl, det, val) => `<div class="cb-linea ${cls}"><div>${lbl}<small>${det}</small></div><div class="cb-importe">${val}</div></div>`;
    const bruto = fila('', 'Importe bruto a certificar', `${ac.items} ${ac.items === 1 ? 'ítem' : 'ítems'} · ${ac.equipos} ${ac.equipos === 1 ? 'equipo' : 'equipos'}${ac.horas ? ` · ${uso(ac.horas)} hs efectivas` : ''}`, `<span id="cb-a-bruto">${usd(a.bruto)}</span>`);
    let desc;
    let total;
    let nota = '';
    if (a.imputada) {
      const d = a.descuento;
      const manual = d.manual !== null;
      const p = v.periodo;
      const auto = `${lt(p.litros_liquidados)} l × ${nf(p.precio_litro, 4)} ${mon()}/l · liquidación del cliente`;
      const ctrl = S.editDesc ? `<input type="number" class="input num" id="cb-a-desc" aria-label="Descuento de combustible" min="0" step="0.01" value="${d.aplicado}" style="width:140px"><button type="button" class="btn btn-sm btn-primary" data-cb="guardarDesc">Guardar</button><button type="button" class="btn btn-sm" data-cb="cancelarDesc">Cancelar</button>`
        : `${manual ? chip('warn', 'editado') : chip('muted', 'automático')}<span class="cb-resta" id="cb-a-aplicado">− ${usd(d.aplicado)}</span>${edita && ac.editable ? `<button type="button" class="btn btn-sm" data-cb="editarDesc">Editar</button>${manual ? '<button type="button" class="btn btn-sm" data-cb="restaurarDesc">Restaurar</button>' : ''}` : ''}`;
      desc = fila('', 'Combustible provisto por el cliente', manual ? `Importe manual · automático: <b id="cb-a-auto">${usd(d.automatico)}</b> (${auto})` : auto, ctrl);
      total = fila('total', 'Neto a facturar', '', `<span id="cb-a-neto">${usd(a.neto)}</span>`);
      if (edita && !ac.editable) nota = callout('info', ac.certificado ? 'El acta ya tiene un certificado: para cambiar el descuento hay que anularlo.' : 'El acta está cerrada: para cambiar el descuento hay que reabrirla.');
    } else if (cerrado()) {
      desc = fila('', 'Combustible provisto por el cliente', 'Liquidado por el cliente, sin imputar', `${chip('bad', 'sin imputar')}<span class="cb-resta">− ${usd(v.periodo.total_liquidado)}</span>`);
      total = fila('total', 'Neto del acta, sin el descuento', '', `<span id="cb-a-neto">${usd(a.bruto)}</span>`);
      nota = callout('bad', `El descuento <b>no está en el acta</b>${ac.certificado ? `, porque ya tiene el certificado ${ac.certificado.numero ? `N.º ${ac.certificado.numero}` : 'en borrador'}. Anule ese certificado para imputarlo, o cargue el descuento directamente en él` : ''}.${elegir}`);
    } else {
      desc = fila('', 'Combustible provisto por el cliente', `${lt(t.entregado)} l entregados, sin precio ni total informado`, '<span class="muted">pendiente de valorizar</span>');
      total = fila('total', 'Neto provisorio · sin cierre de combustible', '', `<span id="cb-a-neto">${usd(a.bruto)}</span>`);
      nota = callout('warn', `<b>El acta no debería cerrarse antes que el combustible.</b> Mientras el período esté abierto el neto es provisorio: falta descontar ${lt(t.entregado)} l todavía sin valorizar.`);
    }
    return bloque(5, 'Impacto en el acta de medición', `${linkActa(ac.id, `Acta N.º ${ac.numero} · ${ac.orden_compra}`)}<span class="muted">${mon()}</span>`, `<div class="card-body">${bruto}${desc}${total}${nota ? `<div style="margin-top:16px">${nota}</div>` : ''}</div>`);
  }

  // ================================================================= 6 · EQUIPOS
  function bEquipos() {
    const eq = S.v.equipos;
    const max = Math.max(1, ...eq.map((x) => x.litros));
    return bloque(6, 'Consumo por equipo', '<span class="muted">l/h o l/100 km según lo que mide cada equipo</span>', `<div class="table-wrap is-auto" style="margin-top:12px"><table class="tbl tbl-static" data-sin-anchos>
      <colgroup><col style="width:84px"><col><col style="width:80px"><col style="width:100px"><col style="width:100px"><col style="width:110px"><col style="width:150px"><col style="width:170px"></colgroup>
      <thead><tr><th>CI</th><th>Equipo</th><th class="num">Partes</th><th class="num">Horas</th><th class="num">Km</th><th class="num">Gasoil (l)</th><th class="num">Rendimiento</th><th>% del consumo</th></tr></thead><tbody>
      ${eq.map((x) => `<tr data-cb-eq="${e(x.ci)}"><td class="mono"><b>${e(x.ci)}</b></td><td title="${e(x.descripcion)}">${e(x.descripcion)}</td><td class="num">${x.partes}</td><td class="num">${x.horas ? uso(x.horas) : '—'}</td><td class="num">${x.km ? uso(x.km) : '—'}</td><td class="num">${lt(x.litros)}</td>
        <td class="num">${x.rendimiento === null ? '—' : `${nf(x.rendimiento, 2)} ${x.unidad === 'km' ? 'l/100 km' : 'l/h'}`}</td><td><div class="cell-flex"><div class="bar" style="flex:1"><span style="width:${(Math.max(0, x.litros) / max) * 100}%"></span></div><span class="num" style="width:52px">${nf(x.pct, 1)} %</span></div></td></tr>`).join('')
      || '<tr><td colspan="8" class="empty-cell">Sin partes de este centro de costos en estas fechas.</td></tr>'}</tbody></table></div>`);
  }

  // ================================================================= ACCIONES
  const num = (id) => ($(id).value.trim() === '' ? null : Number($(id).value));
  const acciones = {
    orden() { S.asc = !S.asc; $('cb-b2').outerHTML = bEgresos(); },
    agregar() {
      const hoy = S.op.hoy;
      S.edit = { tipo: 'nueva', datos: { fecha: hoy < S.desde ? S.desde : hoy > S.hasta ? S.hasta : hoy, remito: '', observaciones: '', litros: '' } };
      $('cb-b1').outerHTML = bEntregas();
      $('cb-e-remito').focus();
    },
    editar(id) { S.edit = { id: Number(id) }; $('cb-b1').outerHTML = bEntregas(); $('cb-e-litros').focus(); },
    editarSaldo() { S.edit = { tipo: 'saldo' }; $('cb-b1').outerHTML = bEntregas(); $('cb-e-saldo').focus(); },
    cancelarFila() { S.edit = null; $('cb-b1').outerHTML = bEntregas(); },
    async guardarFila() {
      if (!S.edit) return;
      if (S.edit.tipo === 'saldo') {
        const litros = num('cb-e-saldo');
        await guardarConservando(() => api(`${API}/periodos/${S.v.periodo.id}/saldo-inicial`, 'PUT', { litros }), 'Saldo inicial guardado.');
        return;
      }
      const datos = { centro_costo_id: Number(S.cc), fecha: $('cb-e-fecha').value, remito: $('cb-e-remito').value, observaciones: $('cb-e-obs').value, litros: num('cb-e-litros') };
      if (!datos.fecha || !(datos.litros > 0)) { toast('Complete la fecha y los litros (más de cero).', 'error'); return; }
      const id = S.edit.id;
      await guardarConservando(async () => {
        const r = await api(id ? `${API}/entregas/${id}` : `${API}/entregas`, id ? 'PUT' : 'POST', datos);
        if (r.periodo.desde !== S.desde) toast(`La entrega quedó en el período del ${fF(r.periodo.desde)} al ${fF(r.periodo.hasta)}.`);
      }, 'Entrega guardada.');
    },
    async eliminar(id) {
      const x = S.v.entregas.find((y) => y.id === Number(id));
      if (!await SMG.confirmar('Eliminar entrega', `Se elimina la entrega del ${fF(x.fecha)} por ${lt(x.litros)} l${x.remito ? ` (remito ${x.remito})` : ''}.`, { ok: 'Eliminar', peligro: true })) return;
      await guardarConservando(() => api(`${API}/entregas/${id}`, 'DELETE'), 'Entrega eliminada.');
    },
    async abrir() {
      const a = S.v.abrir;
      if (!await salirDeEdicion()) return;
      const ok = await guardar(async () => {
        await api(`${API}/periodos`, 'POST', { centro_costo_id: Number(S.cc), desde: a.desde, hasta: a.hasta });
        S.desde = a.desde; S.hasta = a.hasta; S.preset = presetDe(a.desde, a.hasta);
      }, 'Período abierto.');
      if (ok) history.replaceState(null, '', `#combustible?cc=${S.cc}&desde=${S.desde}&hasta=${S.hasta}`);
    },
    async eliminarPeriodo() {
      if (!await SMG.confirmar('Eliminar período', `Se elimina el período del ${fF(S.desde)} al ${fF(S.hasta)}. No tiene entregas cargadas; los partes diarios no se tocan.`, { ok: 'Eliminar', peligro: true })) return;
      await guardar(() => api(`${API}/periodos/${S.v.periodo.id}`, 'DELETE'), 'Período eliminado.');
    },
    cargarLiquidacion() {
      const d = datosCierre();
      S.form = { ...d, litros: d.litros === '' ? '' : d.litros };
      $('cb-b3').outerHTML = bCierre();
      $('cb-c-litros').focus();
    },
    cancelarCierre() { S.form = null; $('cb-b3').outerHTML = bCierre(); },
    async cerrar() {
      const f = S.form;
      const x = valoresCierre(f);
      if (!(x.litros > 0) || !(x.precio > 0) || !(x.total > 0)) { toast(`Complete los litros liquidados y el ${f.modo === 'precio' ? 'precio por litro' : 'total'}.`, 'error'); return; }
      if (x.dif && !String(f.obs).trim()) { toast('Los litros no coinciden con los remitos: deje una observación del cierre.', 'error'); $('cb-c-obs').focus(); return; }
      const t = S.v.totales;
      const partes = [`${lt(x.litros)} l a ${nf(x.precio, 4)} = ${usd(x.total)} ${S.v.moneda}.`];
      if (x.dif) partes.push(`Diferencia con los remitos: ${x.dif > 0 ? '+' : ''}${lt(x.dif)} l (${usd(red(x.dif * x.precio, 2))} ${S.v.moneda}).`);
      partes.push(`Pasan ${lt(t.saldo_final)} l de arrastre al período siguiente.`);
      if (t.saldo_final < 0) partes.push('Atención: el saldo del tanque es negativo.');
      if (S.op.hoy <= S.hasta) partes.push(`Atención: el período termina el ${fF(S.hasta)}; después de cerrar no se le pueden cargar entregas.`);
      if (!await SMG.confirmar('Cerrar período', partes.join(' '), { ok: 'Cerrar período' })) return;
      await guardar(() => api(`${API}/periodos/${S.v.periodo.id}/cerrar`, 'POST', { modo_liquidacion: f.modo, litros_liquidados: f.litros, precio_litro: f.precio, total_liquidado: f.total, observacion_cierre: f.obs }), 'Período cerrado.');
    },
    async reabrir() {
      if (!await SMG.confirmar('Reabrir período', 'El período vuelve a quedar sin valorizar y se quita el descuento del acta. La liquidación cargada se conserva para volver a cerrar.', { ok: 'Reabrir' })) return;
      await guardar(() => api(`${API}/periodos/${S.v.periodo.id}/reabrir`, 'POST'), 'Período reabierto.');
    },
    async imputar() { const acta = Number($('cb-a-acta').value); await guardar(() => api(`${API}/periodos/${S.v.periodo.id}/imputar`, 'POST', { acta_id: acta }), 'Descuento imputado al acta.'); },
    editarDesc() { S.editDesc = true; $('cb-b5').outerHTML = bActa(); $('cb-a-desc').focus(); },
    cancelarDesc() { S.editDesc = false; $('cb-b5').outerHTML = bActa(); },
    async guardarDesc() {
      const importe = num('cb-a-desc');
      if (importe === null || importe < 0) { toast('Ingrese el importe del descuento (cero o más).', 'error'); return; }
      await guardar(() => api(`${API}/periodos/${S.v.periodo.id}/descuento`, 'PUT', { importe }), 'Descuento editado.');
    },
    async restaurarDesc() { await guardar(() => api(`${API}/periodos/${S.v.periodo.id}/descuento`, 'PUT', { importe: null }), 'Se restauró el descuento automático.'); },
  };
  // Tocar una entrega no descarta la liquidación que se está cargando.
  async function guardarConservando(fn, msg) {
    const form = S.form;
    const ok = await guardar(fn, msg);
    if (ok && form && abierto()) { S.form = form; render(); }
  }

  async function alClic(ev) {
    const b = ev.target.closest('[data-cb], [data-cb-ir], [data-cb-preset], [data-cb-modo]');
    if (!b || b.disabled) return;
    if (b.dataset.cb) { acciones[b.dataset.cb](b.dataset.id); return; }
    if (b.dataset.cbModo) {
      if (!S.form) return;
      // Al cambiar de modo, lo calculado pasa a ser el punto de partida de lo informado.
      const x = valoresCierre(S.form);
      S.form = { ...S.form, modo: b.dataset.cbModo, precio: x.precio || '', total: x.total || '' };
      $('cb-b3').outerHTML = bCierre();
      return;
    }
    if (b.dataset.cbPreset === 'custom') { $('cb-desde').focus(); return; }
    if (!await salirDeEdicion()) return;
    irA(...(b.dataset.cbIr ? b.dataset.cbIr.split('|') : rango(b.dataset.cbPreset)));
  }

  async function alCambiar(ev) {
    const id = ev.target.id;
    if (!['cb-cc', 'cb-desde', 'cb-hasta', 'cb-periodo'].includes(id)) return;
    const valor = ev.target.value;
    if (!valor) { pintarFiltros(); return; }
    if (!await salirDeEdicion()) { pintarFiltros(); return; }
    if (id === 'cb-cc') { S.cc = valor; SMG.prefs.set(PREF, valor); irA(...periodoInicial()); return; }
    if (id === 'cb-periodo') { irA(...valor.split('|')); return; }
    let [d, h] = [$('cb-desde').value, $('cb-hasta').value];
    if (d > h) { if (id === 'cb-desde') h = d; else d = h; }
    irA(d, h);
  }

  function alEscribir(ev) {
    const k = ev.target.dataset.cbC;
    if (!k || !S.form) return;
    S.form[k] = ev.target.value;
    calcularCierre();
  }

  // ================================================================= ENTRADA
  window.cbAbrir = async () => {
    if (!root()) return;
    if (!$('cb-cuerpo')) armar();
    if (!puede('consultar')) { $('cb-cuerpo').innerHTML = callout('bad', 'Su usuario no tiene habilitada la consulta de combustible.'); return; }
    const q = new URLSearchParams(location.hash.split('?')[1] || '');
    try {
      S.op = await api(`${API}/opciones`);
      if (!S.op.centros.length) {
        $('cb-filtros').closest('section').hidden = true;
        $('cb-cuerpo').innerHTML = `<section class="card"><div class="empty-state">${ic('fuel')}<b>Ninguna obra con combustible del cliente</b>Marque «Combustible provisto por el cliente» en el centro de costos que corresponda.${opTienePanel('centros_costos') ? '<a class="kpi-link" href="#centros">Ir a Centros de costos</a>' : ''}</div></section>`;
        return;
      }
      $('cb-filtros').closest('section').hidden = false;
      const existe = (id) => S.op.centros.some((c) => String(c.id) === String(id));
      const pedido = [q.get('cc'), S.cc, SMG.prefs.get(PREF, '')].find((x) => x && existe(x));
      const cambio = String(pedido || S.op.centros[0].id) !== String(S.cc);
      S.cc = pedido || S.op.centros[0].id;
      const fecha = /^\d{4}-\d{2}-\d{2}$/;
      const [d, h] = fecha.test(q.get('desde') || '') && fecha.test(q.get('hasta') || '') ? [q.get('desde'), q.get('hasta')]
        : S.desde && !cambio ? [S.desde, S.hasta] : periodoInicial();
      await irA(d, h);
    } catch (err) { $('cb-cuerpo').innerHTML = callout('bad', e(err.message)); }
  };
})();
