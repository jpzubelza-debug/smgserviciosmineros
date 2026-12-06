/* Mantenimiento › Preventivo › Proyección.
 * Estima la fecha de cada servicio futuro (intervalo del plan ÷ ritmo diario del equipo) y consolida los insumos.
 * Los datos salen de /api/mantenimiento/preventivo/{proyeccion, ritmo, insumos, productos}; el PDF lo arma el backend.
 * Uso (desde mantenimiento.html): MtProyeccion.pintar(contenedor, { puedeGestionar, toast }).
 */
(() => {
  'use strict';
  const API = '/api/mantenimiento/preventivo';
  const CLAVE = 'mt_proyeccion';
  const esc = (v) => String(v ?? '').replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;').replace(/"/g, '&quot;');
  const F = (n, d = 2) => Number(n || 0).toLocaleString('es-AR', { maximumFractionDigits: d });
  const fmt = (iso) => (iso ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(2, 4)}` : '—');
  const addD = (iso, n) => { const d = new Date(`${iso}T00:00:00`); d.setDate(d.getDate() + n); return d.toISOString().slice(0, 10); };
  const esLitro = (u) => /^(l|lt|lts|litro|litros)\b/i.test(String(u || '').trim());
  const ESTADO = { VENCIDO: ['chip-bad', 'Atrasado'], AVISO: ['chip-warn', 'Dentro del aviso'], PROGRAMADO: ['chip-ok', 'Programado'] };
  const ACTUAL = { VENCIDO: ['chip-bad', 'Vencido'], PROXIMO: ['chip-warn', 'Próximo'], AL_DIA: ['chip-ok', 'Al día'],
    REVISAR: ['chip-muted', 'Revisar lectura'], SIN_LECTURA: ['chip-muted', 'Sin lectura'] };
  const ORIGEN = { MANUAL: 'manual', REAL_30: 'real 30 d', REAL_90: 'real 90 d', NINGUNO: '—' };
  const ACCION = [['MOD', 'Reemplaza'], ['ADD', 'Agrega'], ['DEL', 'Quita']];
  const FORMA = {
    VENCIDO: '<svg width="13" height="13" viewBox="0 0 12 12" aria-label="Atrasado"><polygon points="6,1 11,10.5 1,10.5" fill="var(--danger)" stroke="var(--surface)" stroke-width="1.2"/></svg>',
    AVISO: '<svg width="13" height="13" viewBox="0 0 12 12" aria-label="Dentro del aviso"><circle cx="6" cy="6" r="5" fill="var(--warning)" stroke="var(--surface)" stroke-width="1.2"/></svg>',
    PROGRAMADO: '<svg width="13" height="13" viewBox="0 0 12 12" aria-label="Programado"><rect x="1.5" y="1.5" width="9" height="9" rx="1.5" fill="var(--success)" stroke="var(--surface)" stroke-width="1.2"/></svg>',
  };
  const chip = ([c, t]) => `<span class="chip ${c}"><span class="chip-dot"></span>${esc(t)}</span>`;

  const CSS = `
  .px-bar { display:flex; flex-wrap:wrap; gap:var(--s4); align-items:flex-end; padding:var(--s3) var(--s4); }
  .px-f { display:flex; flex-direction:column; gap:6px; }
  .px-f > label { color:var(--text-muted); font-size:var(--fs-label); font-weight:500; }
  .px-eq { position:relative; }
  .px-eqbtn { min-width:220px; justify-content:space-between; }
  .px-menu { position:absolute; z-index:40; top:calc(100% + 6px); left:0; width:360px; max-height:360px; overflow:auto; background:var(--surface);
    border:1px solid var(--border-strong); border-radius:var(--r-card); padding:6px; box-shadow:0 14px 40px rgba(0,0,0,.35); }
  .px-menu[hidden] { display:none; }
  .px-menu .hd { display:flex; gap:6px; padding:4px 6px 8px; border-bottom:1px solid var(--border); margin-bottom:4px; }
  .px-menu label { display:flex; gap:8px; align-items:center; padding:5px 6px; border-radius:6px; cursor:pointer; font-size:12.5px; }
  .px-menu label:hover { background:var(--surface-2); }
  .px-menu .tag { margin-left:auto; font-size:11px; color:var(--text-faint); white-space:nowrap; }
  .px-sub { display:flex; gap:2px; border-bottom:1px solid var(--border); }
  .px-sub button { background:transparent; border:0; border-bottom:2px solid transparent; color:var(--text-muted); padding:9px 14px; cursor:pointer; margin-bottom:-1px; font:inherit; }
  .px-sub button[aria-selected="true"] { color:var(--text); border-bottom-color:var(--accent); font-weight:600; }
  .px-card { padding:var(--s4); }
  .px-card h3 { margin:0 0 2px; font-size:var(--fs-section); font-weight:600; }
  .px-card .hint { margin:0 0 var(--s3); color:var(--text-muted); font-size:12px; }
  .px-grid2 { display:grid; grid-template-columns:repeat(auto-fit, minmax(min(460px,100%),1fr)); gap:var(--s4); }
  .px-legend { display:flex; gap:16px; flex-wrap:wrap; font-size:12px; color:var(--text-muted); margin-bottom:10px; }
  .px-legend span { display:inline-flex; align-items:center; gap:6px; }
  .px-gantt { overflow-x:auto; }
  .px-grow { display:grid; grid-template-columns:240px minmax(360px,1fr); gap:10px; align-items:center; }
  .px-glbl { font-size:12.5px; overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
  .px-track { position:relative; height:26px; background:var(--surface-2); border-radius:5px; }
  .px-axis { position:relative; height:16px; border-bottom:1px solid var(--border); }
  .px-axis span { position:absolute; font-size:10.5px; color:var(--text-faint); white-space:nowrap; }
  .px-tick { position:absolute; top:0; bottom:0; width:1px; background:var(--border); }
  .px-mark { position:absolute; top:50%; transform:translate(-50%,-50%); cursor:help; line-height:0; }
  .px-bars { display:flex; flex-direction:column; gap:7px; }
  .px-brow { display:grid; grid-template-columns:200px 1fr 90px; gap:10px; align-items:center; font-size:12.5px; }
  .px-brow .l { overflow:hidden; text-overflow:ellipsis; white-space:nowrap; }
  .px-brow .t { background:var(--surface-2); border-radius:4px; height:16px; overflow:hidden; }
  .px-brow .f { height:100%; background:var(--accent); border-radius:0 4px 4px 0; }
  .px-brow .v { text-align:right; color:var(--text-muted); font-variant-numeric:tabular-nums; }
  .px-in { width:84px; height:30px; text-align:right; }
  .px-in.sm { width:62px; }
  .px-warn td { background:var(--warning-soft); }
  .px-combo { position:relative; min-width:280px; flex:1 1 280px; }
  .px-combo .lst { position:absolute; z-index:30; left:0; right:0; top:calc(100% + 4px); max-height:260px; overflow:auto; background:var(--surface);
    border:1px solid var(--border-strong); border-radius:var(--r-ctl); box-shadow:0 12px 30px rgba(0,0,0,.3); }
  .px-combo .lst[hidden] { display:none; }
  .px-combo .op { padding:6px 10px; cursor:pointer; font-size:12.5px; display:flex; gap:8px; }
  .px-combo .op:hover, .px-combo .op.on { background:var(--surface-2); }
  .px-add { display:flex; gap:8px; flex-wrap:wrap; align-items:flex-end; margin-top:var(--s3); padding-top:var(--s3); border-top:1px dashed var(--border); }
  .px-plan { margin-bottom:var(--s5); }
  .px-plan:last-child { margin-bottom:0; }
  .px-pdfbar { display:flex; justify-content:space-between; align-items:center; gap:12px; flex-wrap:wrap; padding:var(--s3) var(--s4); }
  .px-pdf { width:100%; height:760px; border:1px solid var(--border); border-radius:var(--r-card); background:#fff; }
  @media (max-width:900px) { .px-grow { grid-template-columns:140px minmax(300px,1fr); } .px-pdf { height:520px; } .px-brow { grid-template-columns:130px 1fr 70px; } }`;

  const st = { cont: null, ctx: null, ritmos: [], datos: null, editor: null, sel: null, H: 90, base: 'manual', sub: 'proy', pdfUrl: null, seq: 0 };

  function cargarPrefs() {
    try {
      const d = JSON.parse(localStorage.getItem(CLAVE) || '{}');
      if (Array.isArray(d.sel)) st.sel = new Set(d.sel);
      if (d.H) st.H = d.H;
      if (['manual', 'd30', 'd90'].includes(d.base)) st.base = d.base;
      if (d.sub) st.sub = d.sub;
    } catch { /* sin almacenamiento */ }
  }
  function guardarPrefs() {
    try { localStorage.setItem(CLAVE, JSON.stringify({ sel: st.sel ? [...st.sel] : null, H: st.H, base: st.base, sub: st.sub })); } catch { /* sin almacenamiento */ }
  }

  async function api(path, opts = {}) {
    const r = await fetch(path, { credentials: 'same-origin', headers: opts.body ? { 'Content-Type': 'application/json' } : {}, ...opts });
    let d = null; try { d = await r.json(); } catch { /* sin JSON */ }
    if (r.status === 401) { location.href = '/login'; throw new Error('Sesión vencida'); }
    if (!r.ok) throw new Error((d && typeof d.detail === 'string' && d.detail) || `Error ${r.status}`);
    return d;
  }
  const enviar = (p, body, method = 'POST') => api(p, { method, body: JSON.stringify(body || {}) });
  const toast = (m, err) => (st.ctx.toast ? st.ctx.toast(m, err) : (err ? alert(m) : null));
  const $ = (sel) => st.cont.querySelector(sel);
  const $$ = (sel) => [...st.cont.querySelectorAll(sel)];

  const conRitmo = (r) => r.hs_dia != null || r.km_dia != null
    || (st.base === 'd30' && (r.hs_dia_30 > 0 || r.km_dia_30 > 0)) || (st.base === 'd90' && (r.hs_dia_90 > 0 || r.km_dia_90 > 0));
  const seleccion = () => (st.sel ? st.ritmos.filter((r) => st.sel.has(r.ci)).map((r) => r.ci) : st.ritmos.map((r) => r.ci));
  const etiqueta = (e) => {
    const d = String(e.display || ''), pre = `${e.ci} - `;
    const resto = d.toUpperCase().startsWith(pre.toUpperCase()) ? d.slice(pre.length) : d.toUpperCase() === String(e.ci).toUpperCase() ? '' : d;
    return `<b>${esc(e.ci)}</b>${resto ? ` <span class="muted small">${esc(resto)}</span>` : ''}`;
  };

  // ------------------------------------------------------------------ armado
  async function pintar(cont, ctx) {
    st.cont = cont; st.ctx = ctx || {};
    if (!document.getElementById('px-css')) { const s = document.createElement('style'); s.id = 'px-css'; s.textContent = CSS; document.head.appendChild(s); }
    cargarPrefs();
    cont.innerHTML = `
      <div class="card px-bar">
        <div class="px-f px-eq"><label>Equipos</label>
          <button type="button" class="btn px-eqbtn" id="px-eqbtn"><span id="px-eqlbl">Cargando…</span><svg class="i" aria-hidden="true"><use href="#i-chevron-down"/></svg></button>
          <div class="px-menu" id="px-menu" hidden><div class="hd"><button class="btn btn-sm" data-pick="todos">Todos</button><button class="btn btn-sm" data-pick="ninguno">Ninguno</button><button class="btn btn-sm" data-pick="ritmo">Solo con ritmo</button></div><div id="px-eqlist"></div></div></div>
        <div class="px-f"><label>Horizonte</label><div class="seg" id="px-h">${[30, 60, 90, 180].map((h) => `<button type="button" data-h="${h}" aria-pressed="${st.H === h}">${h} d</button>`).join('')}</div></div>
        <div class="px-f"><label>A medida (días)</label><input class="input" type="number" id="px-hc" min="7" max="730" step="1" value="${st.H}" style="width:96px"></div>
        <div class="px-f"><label>Ritmo por defecto</label><div class="seg" id="px-b">${[['manual', 'Manual'], ['d30', 'Real 30 d'], ['d90', 'Real 90 d']].map(([v, t]) => `<button type="button" data-b="${v}" aria-pressed="${st.base === v}" title="${v === 'manual' ? 'Solo equipos con ritmo cargado a mano' : 'Para los equipos sin ritmo manual se usa el promedio real; el manual manda siempre'}">${t}</button>`).join('')}</div></div>
        <div style="margin-left:auto;display:flex;gap:8px"><button class="btn btn-primary" id="px-pdf"><svg class="i" aria-hidden="true"><use href="#i-download"/></svg>Exportar PDF</button></div>
      </div>
      <div id="px-visor"></div>
      <div class="kpis kpis-tight" id="px-kpis"></div>
      <div id="px-avisos"></div>
      <nav class="px-sub" role="tablist">${[['proy', 'Proyección'], ['ritmo', 'Ritmo diario'], ['insumos', 'Insumos proyectados'], ['bom', 'Insumos del plan']].map(([k, t]) => `<button type="button" role="tab" data-sub="${k}" aria-selected="${st.sub === k}">${t}</button>`).join('')}</nav>
      <div id="px-body"><div class="card empty">Cargando…</div></div>`;
    enlazarBarra();
    try {
      st.ritmos = await api(`${API}/ritmo`);
    } catch (e) { $('#px-body').innerHTML = `<div class="card empty">${esc(e.message)}</div>`; return; }
    if (st.sel) st.sel = new Set([...st.sel].filter((ci) => st.ritmos.some((r) => r.ci === ci)));
    pintarMenu();
    await recalcular();
  }

  function enlazarBarra() {
    $('#px-eqbtn').addEventListener('click', (e) => { e.stopPropagation(); $('#px-menu').hidden = !$('#px-menu').hidden; });
    document.addEventListener('click', cerrarMenu);
    $('#px-menu').addEventListener('click', (e) => {
      const p = e.target.dataset.pick; if (!p) return;
      if (p === 'todos') st.sel = null;
      if (p === 'ninguno') st.sel = new Set();
      if (p === 'ritmo') st.sel = new Set(st.ritmos.filter(conRitmo).map((r) => r.ci));
      pintarMenu(); recalcular();
    });
    $('#px-menu').addEventListener('change', (e) => {
      const ci = e.target.dataset.ci; if (!ci) return;
      if (!st.sel) st.sel = new Set(st.ritmos.map((r) => r.ci));
      if (e.target.checked) st.sel.add(ci); else st.sel.delete(ci);
      pintarMenu(); recalcular();
    });
    $('#px-h').addEventListener('click', (e) => { const h = +e.target.dataset.h; if (!h) return; ponerH(h); });
    $('#px-hc').addEventListener('change', (e) => ponerH(Math.max(7, Math.min(730, Math.round(+e.target.value) || 90))));
    $('#px-b').addEventListener('click', (e) => {
      const b = e.target.dataset.b; if (!b) return;
      st.base = b; $$('#px-b button').forEach((x) => x.setAttribute('aria-pressed', String(x.dataset.b === b)));
      pintarMenu(); recalcular();
    });
    st.cont.querySelector('.px-sub').addEventListener('click', (e) => {
      const s = e.target.dataset.sub; if (!s) return;
      st.sub = s; $$('.px-sub button').forEach((x) => x.setAttribute('aria-selected', String(x.dataset.sub === s)));
      guardarPrefs(); pintarCuerpo();
    });
    $('#px-pdf').addEventListener('click', exportarPdf);
  }
  function cerrarMenu(e) {
    if (!st.cont || !document.body.contains(st.cont)) { document.removeEventListener('click', cerrarMenu); return; }
    if (!e.target.closest('.px-eq')) { const m = $('#px-menu'); if (m) m.hidden = true; }
  }
  function ponerH(h) {
    st.H = h; $('#px-hc').value = h;
    $$('#px-h button').forEach((x) => x.setAttribute('aria-pressed', String(+x.dataset.h === h)));
    recalcular();
  }

  function pintarMenu() {
    const sel = new Set(seleccion());
    $('#px-eqlist').innerHTML = st.ritmos.map((r) => `<label><input type="checkbox" data-ci="${esc(r.ci)}" ${sel.has(r.ci) ? 'checked' : ''}>
      <span>${etiqueta(r)}</span><span class="tag">${esc(r.planes.join(', '))}${conRitmo(r) ? '' : ' · sin ritmo'}</span></label>`).join('')
      || '<div class="empty small">No hay equipos asignados a planes de preventivo.</div>';
    $('#px-eqlbl').textContent = !st.sel || sel.size === st.ritmos.length ? `Todos (${st.ritmos.length})` : `${sel.size} equipo${sel.size === 1 ? '' : 's'}`;
  }

  async function recalcular() {
    guardarPrefs();
    cerrarVisor();
    const cis = seleccion();
    const n = ++st.seq;
    if (!cis.length) { st.datos = { horizonte: st.H, hoy: new Date().toISOString().slice(0, 10), equipos: [], insumos: [] }; pintarTodo(); return; }
    try {
      const q = new URLSearchParams({ cis: st.sel ? cis.join(',') : '', dias: st.H, base: st.base });
      const d = await api(`${API}/proyeccion?${q}`);
      if (n !== st.seq) return; // llegó una respuesta vieja
      st.datos = d;
      pintarTodo();
    } catch (e) { toast(e.message, true); }
  }

  // ------------------------------------------------------------------ vista
  const servicios = () => {
    const filas = [];
    (st.datos.equipos || []).forEach((e) => e.ciclos.forEach((c) => filas.push({ e, c })));
    return filas.sort((a, b) => a.c.dia - b.c.dia || a.e.ci.localeCompare(b.e.ci));
  };

  function pintarTodo() { pintarKpis(); pintarAvisos(); pintarCuerpo(); }

  function pintarKpis() {
    const d = st.datos, filas = servicios();
    const prim = filas[0];
    const atras = filas.filter((f) => f.c.estado === 'VENCIDO').length;
    const comprar = d.insumos.filter((i) => i.a_comprar > 0).length;
    const litros = d.insumos.filter((i) => esLitro(i.unidad)).reduce((s, i) => s + i.requerido, 0);
    const eq = new Set(d.equipos.map((e) => e.ci)).size;
    const k = (v, t, sub, nivel = '') => `<div class="card kpi ${nivel}"><div class="kpi-label">${t}</div><div class="kpi-value">${v}</div><div class="kpi-sub">${sub}</div></div>`;
    $('#px-kpis').innerHTML = [
      k(filas.length, 'Servicios proyectados', `en ${d.horizonte} días · ${eq} equipo${eq === 1 ? '' : 's'}`),
      k(atras, 'Atrasados hoy', atras ? 'requieren OT inmediata' : 'ninguno vencido', atras ? 'is-danger' : ''),
      k(prim ? fmt(prim.c.fecha) : '—', 'Próximo servicio', prim ? `${esc(prim.e.ci)} · ${esc(prim.e.plan)}` : 'sin proyección'),
      k(comprar, 'Insumos a comprar', comprar ? 'referencias con faltante' : 'stock suficiente', comprar ? 'is-danger' : ''),
      k(`${F(litros, 1)} <small>L</small>`, 'Aceite y fluidos', 'insumos en litros del horizonte'),
    ].join('');
  }

  function pintarAvisos() {
    const sinBom = [...new Set(st.datos.equipos.filter((e) => e.sin_insumos && e.ciclos.length).map((e) => e.plan))];
    $('#px-avisos').innerHTML = sinBom.length ? `<div class="callout warn" style="margin:0"><svg class="i" aria-hidden="true"><use href="#i-alert"/></svg>
      <div>${sinBom.length === 1 ? 'El plan' : 'Los planes'} <b>${sinBom.map(esc).join(', ')}</b> no ${sinBom.length === 1 ? 'tiene' : 'tienen'} insumos cargados: sus servicios se proyectan igual, pero no suman al consolidado. Cargalos en «Insumos del plan».</div></div>` : '';
  }

  function pintarCuerpo() {
    ({ proy: vistaProyeccion, ritmo: vistaRitmo, insumos: vistaInsumos, bom: vistaBom })[st.sub]();
  }

  function vistaProyeccion() {
    const d = st.datos, filas = servicios(), H = d.horizonte;
    const sin = d.equipos.filter((e) => e.sin_ritmo);
    const multi = {}; d.equipos.forEach((e) => { multi[e.ci] = (multi[e.ci] || 0) + 1; });
    $('#px-body').innerHTML = `
      <div class="card px-card"><h3>Línea de tiempo</h3><p class="hint">Cada marca es un servicio proyectado. La forma repite el estado, así que no depende del color.</p>
        <div class="px-legend"><span>${FORMA.VENCIDO} Vencido / atrasado</span><span>${FORMA.AVISO} Dentro del aviso</span><span>${FORMA.PROGRAMADO} Programado</span></div>
        <div class="px-gantt" id="px-gantt"></div></div>
      <div class="px-grid2">
        <div class="card px-card"><h3>Carga de servicios por semana</h3><p class="hint">Cuántos preventivos caen en cada semana del horizonte.</p><div id="px-sem"></div></div>
        <div class="card px-card"><h3>Equipos sin proyección</h3><p class="hint">Sin ritmo diario no hay fecha posible. Cargalo en «Ritmo diario».</p><div id="px-sin"></div></div>
      </div>
      <div class="card px-card"><h3>Servicios proyectados</h3><p class="hint">${filas.length} servicio${filas.length === 1 ? '' : 's'} en los próximos ${H} días, ordenados por fecha.</p>
        <div class="mt-scroll"><table class="mt-tbl"><thead><tr><th>Equipo</th><th>Plan</th><th class="num">Servicio</th><th class="num">Ritmo</th><th class="num">Restante</th><th>Vence por</th><th>Fecha estimada</th><th class="num">En</th><th class="num">Horómetro est.</th><th>Estado</th></tr></thead>
        <tbody>${filas.map(({ e, c }) => `<tr><td>${etiqueta(e)}</td><td>${esc(e.plan)}</td><td class="num">#${c.n}</td>
          <td class="num">${F(e.ritmo.hs_dia)} h/d${e.ritmo.km_dia ? ` · ${F(e.ritmo.km_dia)} km/d` : ''}<div class="small muted">${ORIGEN[e.ritmo.origen]}</div></td>
          <td class="num">${c.n === 1 ? restanteTxt(e) : intervaloTxt(e)}</td><td>${esc(c.vence_por)}</td>
          <td><b>${fmt(c.fecha)}</b></td><td class="num">${c.dia} d</td><td class="num">${c.horometro_estimado != null ? `${F(c.horometro_estimado, 0)} h` : '—'}</td>
          <td>${chip([ESTADO[c.estado][0], c.estado === 'VENCIDO' && c.atraso ? `Atrasado ${c.atraso} d` : ESTADO[c.estado][1]])}</td></tr>`).join('')
          || '<tr><td colspan="10" class="empty">Sin servicios en el horizonte.</td></tr>'}</tbody></table></div></div>`;

    // línea de tiempo
    if (!filas.length) { $('#px-gantt').innerHTML = '<div class="empty">No hay servicios proyectados. Elegí equipos con ritmo cargado o ampliá el horizonte.</div>'; }
    else {
      const step = H <= 30 ? 7 : H <= 90 ? 15 : H <= 365 ? 30 : 60, ticks = [];
      for (let t = 0; t <= H; t += step) ticks.push(t);
      const pos = (x) => `${(x / H) * 100}%`;
      const eje = `<div class="px-grow" style="margin-bottom:6px"><div></div><div class="px-axis">${ticks.map((t) => {
        const pc = (t / H) * 100; const tx = pc < 4 ? '0' : pc > 92 ? '-100%' : '-50%';
        return `<span style="left:${pc}%;transform:translateX(${tx})">${fmt(addD(d.hoy, t))}</span>`; }).join('')}</div></div>`;
      const grid = ticks.map((t) => `<span class="px-tick" style="left:${pos(t)}"></span>`).join('');
      const filasG = d.equipos.filter((e) => e.ciclos.length).map((e) => `<div class="px-grow">
        <div class="px-glbl" title="${esc(e.display)} · ${esc(e.plan)}">${etiqueta(e)}${multi[e.ci] > 1 ? ` <span class="small muted">· ${esc(e.plan)}</span>` : ''}</div>
        <div class="px-track">${grid}${e.ciclos.map((c) => `<span class="px-mark" style="left:${pos(c.dia)}" title="${esc(e.ci)} · ${esc(e.plan)} · servicio #${c.n} · ${fmt(c.fecha)}${c.atraso ? ` · atrasado ${c.atraso} d` : ` · en ${c.dia} d`}">${FORMA[c.estado]}</span>`).join('')}</div></div>`).join('');
      $('#px-gantt').innerHTML = `${eje}<div style="display:flex;flex-direction:column;gap:5px">${filasG}</div>`;
    }

    // semanas
    const nSem = Math.max(1, Math.ceil(H / 7)), c = new Array(nSem).fill(0);
    filas.forEach((f) => { c[Math.min(nSem - 1, Math.floor(f.c.dia / 7))]++; });
    const max = Math.max(...c, 1);
    $('#px-sem').innerHTML = filas.length ? `<div class="px-bars">${c.map((v, i) => `<div class="px-brow"><div class="l">Sem. del ${fmt(addD(d.hoy, i * 7))}</div>
      <div class="t" title="${v} servicio(s)"><div class="f" style="width:${(v / max) * 100}%"></div></div><div class="v">${v}</div></div>`).join('')}</div>` : '<div class="empty">Sin datos.</div>';

    // sin proyección
    $('#px-sin').innerHTML = sin.length ? `<table class="mt-tbl"><thead><tr><th>Equipo</th><th>Plan</th><th>Motivo</th><th>Último parte</th><th>Estado actual</th></tr></thead><tbody>${sin.map((e) => `
      <tr class="px-warn"><td>${etiqueta(e)}</td><td>${esc(e.plan)}</td><td>${esc(e.motivo || '')}</td><td>${fmt(e.ultimo_parte)}</td><td>${chip(ACTUAL[e.estado_actual] || ['chip-muted', e.estado_actual])}</td></tr>`).join('')}</tbody></table>`
      : '<div class="empty">Todos los equipos seleccionados tienen ritmo cargado.</div>';
  }
  const restanteTxt = (e) => {
    const c = e.componentes.find((x) => x.clave === ({ horas: 'hs', km: 'km', 'días': 'dias' })[e.vence_por]) || e.componentes[0];
    if (!c || c.restante == null) return '—';
    return `${F(c.restante, 1)} ${({ hs: 'h', km: 'km', dias: 'd' })[c.clave]}`;
  };
  const intervaloTxt = (e) => [e.intervalo_hs ? `${F(e.intervalo_hs, 0)} h` : '', e.intervalo_km ? `${F(e.intervalo_km, 0)} km` : '', e.intervalo_dias ? `${e.intervalo_dias} d` : ''].filter(Boolean).join(' / ');

  // ------------------------------------------------------------------ ritmo diario
  function vistaRitmo() {
    const gestionar = !!st.ctx.puedeGestionar;
    const sel = new Set(seleccion());
    const lista = st.ritmos.filter((r) => sel.has(r.ci));
    const inp = (r, campo) => gestionar ? `<input class="input px-in" type="number" min="0" step="0.1" value="${r[campo] ?? ''}" placeholder="—" data-rit="${campo}" data-ci="${esc(r.ci)}">` : (r[campo] != null ? F(r[campo]) : '—');
    $('#px-body').innerHTML = `<div class="card px-card"><h3>Ritmo diario por equipo</h3>
      <p class="hint">Proyecta el valor <b>manual</b>; si está vacío, se usa el ritmo por defecto de la barra (${st.base === 'manual' ? 'ahora: ninguno, el equipo queda sin proyección' : st.base === 'd30' ? 'ahora: real 30 d' : 'ahora: real 90 d'}). Los promedios reales salen de los partes diarios sobre días calendario, con cada parte acotado a 24 h. El ritmo es del equipo: vale para todos sus planes.</p>
      <div class="mt-scroll"><table class="mt-tbl"><thead><tr><th>Equipo</th><th>Planes</th><th class="num">h/día manual</th><th class="num">km/día manual</th><th class="num">Real 30 d</th><th class="num">Real 90 d</th><th class="num">Días con parte (90 d)</th><th>Último parte</th><th></th></tr></thead>
      <tbody>${lista.map((r) => `<tr class="${conRitmo(r) ? '' : 'px-warn'}"><td>${etiqueta(r)}${r.actualizado_por ? `<div class="small muted">${esc(r.actualizado_por)} · ${fmt((r.actualizado_en || '').slice(0, 10))}</div>` : ''}</td>
        <td class="small">${esc(r.planes.join(', '))}</td><td class="num">${inp(r, 'hs_dia')}</td><td class="num">${inp(r, 'km_dia')}</td>
        <td class="num">${F(r.hs_dia_30)} h${r.km_dia_30 ? ` · ${F(r.km_dia_30)} km` : ''}</td><td class="num">${F(r.hs_dia_90)} h${r.km_dia_90 ? ` · ${F(r.km_dia_90)} km` : ''}</td>
        <td class="num">${r.dias_con_parte_90}</td><td class="small">${fmt(r.ultimo_parte)}</td>
        <td style="white-space:nowrap">${gestionar ? `<button class="btn btn-sm" data-usar="30" data-ci="${esc(r.ci)}">Usar 30 d</button> <button class="btn btn-sm" data-usar="90" data-ci="${esc(r.ci)}">Usar 90 d</button>${r.hs_dia != null || r.km_dia != null ? ` <button class="btn btn-sm btn-ghost" data-limpiar="${esc(r.ci)}" title="Quitar el valor manual">Quitar</button>` : ''}` : ''}</td></tr>`).join('')
        || '<tr><td colspan="9" class="empty">No hay equipos seleccionados.</td></tr>'}</tbody></table></div></div>`;
    if (!gestionar) return;
    const guardar = async (ci, body) => {
      try {
        const r = await enviar(`${API}/ritmo/${encodeURIComponent(ci)}`, body, 'PUT');
        const i = st.ritmos.findIndex((x) => x.ci === r.ci); if (i >= 0) st.ritmos[i] = r;
        toast('Ritmo guardado'); pintarMenu(); await recalcular();
      } catch (e) { toast(e.message, true); vistaRitmo(); }
    };
    $$('[data-rit]').forEach((el) => el.addEventListener('change', () => {
      const r = st.ritmos.find((x) => x.ci === el.dataset.ci);
      const body = { hs_dia: r.hs_dia, km_dia: r.km_dia, nota: r.nota }; body[el.dataset.rit] = el.value === '' ? null : el.value;
      guardar(r.ci, body);
    }));
    $$('[data-usar]').forEach((b) => b.addEventListener('click', () => {
      const r = st.ritmos.find((x) => x.ci === b.dataset.ci), s = b.dataset.usar;
      guardar(r.ci, { hs_dia: Math.round(r[`hs_dia_${s}`] * 100) / 100, km_dia: r[`km_dia_${s}`] ? Math.round(r[`km_dia_${s}`] * 100) / 100 : null, nota: `Promedio real ${s} d` });
    }));
    $$('[data-limpiar]').forEach((b) => b.addEventListener('click', () => guardar(b.dataset.limpiar, { hs_dia: null, km_dia: null })));
  }

  // ------------------------------------------------------------------ insumos proyectados
  function vistaInsumos() {
    const ins = st.datos.insumos;
    const max = Math.max(...ins.map((i) => i.requerido), 1);
    $('#px-body').innerHTML = `<div class="card px-card"><h3>Insumos requeridos en el horizonte</h3>
      <p class="hint">Suma de la lista de insumos de cada servicio proyectado, contra el stock actual de Almacén.</p>
      <div class="mt-scroll"><table class="mt-tbl"><thead><tr><th>Código</th><th>Insumo</th><th>Unidad</th><th class="num">Servicios</th><th class="num">Requerido</th><th class="num">Stock</th><th class="num">Punto de rep.</th><th class="num">A comprar</th><th>Categoría</th></tr></thead>
      <tbody>${ins.map((i) => `<tr><td class="small">${esc(i.codigo)}</td><td>${esc(i.descripcion)}</td><td>${esc(i.unidad)}</td><td class="num">${i.servicios}</td>
        <td class="num"><b>${F(i.requerido)}</b></td><td class="num">${F(i.stock_actual)}</td><td class="num">${i.punto_reposicion != null ? F(i.punto_reposicion) : '—'}</td>
        <td class="num">${i.a_comprar > 0 ? chip(['chip-bad', F(i.a_comprar)]) : '—'}</td><td class="small muted">${esc(i.categoria || '')}</td></tr>`).join('')
        || '<tr><td colspan="9" class="empty">Sin insumos: no hay servicios proyectados o los planes no tienen lista de insumos.</td></tr>'}</tbody></table></div></div>
      <div class="card px-card"><h3>Cantidad requerida por insumo</h3><p class="hint">Total a consumir en el horizonte, de mayor a menor.</p>
        <div class="px-bars">${ins.map((i) => `<div class="px-brow"><div class="l" title="${esc(i.descripcion)}">${esc(i.descripcion)}</div>
          <div class="t" title="${F(i.requerido)} ${esc(i.unidad)} en ${i.servicios} servicio(s)"><div class="f" style="width:${(i.requerido / max) * 100}%"></div></div>
          <div class="v">${F(i.requerido)} ${esc(i.unidad)}</div></div>`).join('') || '<div class="empty">Sin datos.</div>'}</div></div>`;
  }

  // ------------------------------------------------------------------ insumos del plan (BOM) y variantes
  async function vistaBom() {
    $('#px-body').innerHTML = '<div class="card empty">Cargando…</div>';
    try { st.editor = await api(`${API}/insumos`); } catch (e) { $('#px-body').innerHTML = `<div class="card empty">${esc(e.message)}</div>`; return; }
    if (st.sub !== 'bom') return;
    const g = !!st.ctx.puedeGestionar, ed = st.editor;
    const prodTxt = (l) => `<span class="small muted">${esc(l.codigo || '')}</span> ${esc(l.descripcion || `Producto #${l.producto_id}`)}`;
    const cada3 = (l) => l.cantidad * [1, 2, 3].filter((n) => (n - 1) % (l.cada_ciclos || 1) === 0).length;
    const num = (val, attrs, cls = 'px-in') => (g ? `<input class="input ${cls}" type="number" min="0" step="0.5" value="${val ?? ''}" ${attrs}>` : F(val));
    const combo = (id) => `<div class="px-f px-combo" data-combo="${id}"><label>Insumo (catálogo de Almacén)</label><input class="input" type="search" placeholder="Buscar por código o descripción…" autocomplete="off"><div class="lst" hidden></div></div>`;
    $('#px-body').innerHTML = `<div class="card px-card"><h3>Lista de insumos por plan</h3>
      <p class="hint">Lo que consume cada servicio del plan. <b>Cada</b> indica cada cuántos servicios se usa: 1 = todos, 2 = uno por medio, 4 = uno de cada cuatro. Se cuenta desde el próximo servicio.</p>
      ${ed.planes.map((p) => `<div class="px-plan"><div style="display:flex;justify-content:space-between;align-items:baseline;gap:8px;margin-bottom:6px">
          <div><b>${esc(p.nombre)}</b> <span class="small muted">${esc(p.descripcion || '')} · cada ${esc(intervaloTxt(p))}</span></div></div>
        <div class="mt-scroll"><table class="mt-tbl"><thead><tr><th>Insumo</th><th class="num">Cantidad</th><th>Unidad</th><th class="num">Cada</th><th class="num">En 3 servicios</th><th class="num">Stock</th><th></th></tr></thead>
        <tbody>${p.lineas.map((l) => `<tr><td>${prodTxt(l)}</td>
          <td class="num">${num(l.cantidad, `data-lin="${l.id}" data-plan="${p.id}" data-f="cantidad"`)}</td><td>${esc(l.unidad || '')}</td>
          <td class="num">${g ? `<input class="input px-in sm" type="number" min="1" step="1" value="${l.cada_ciclos}" data-lin="${l.id}" data-plan="${p.id}" data-f="cada_ciclos">` : l.cada_ciclos}</td>
          <td class="num small">${F(cada3(l))} ${esc(l.unidad || '')}</td><td class="num">${F(l.stock_actual)}</td>
          <td>${g ? `<button class="btn btn-sm btn-ghost" data-dellin="${l.id}" data-plan="${p.id}" title="Quitar"><svg class="i" aria-hidden="true"><use href="#i-trash"/></svg></button>` : ''}</td></tr>`).join('')
          || '<tr><td colspan="7" class="empty">Sin insumos cargados: los servicios se proyectan igual, sin consumo.</td></tr>'}</tbody></table></div>
        ${g ? `<div class="px-add" data-addplan="${p.id}">${combo(`p${p.id}`)}
          <div class="px-f"><label>Cantidad</label><input class="input px-in" type="number" min="0" step="0.5" data-n="cantidad" value="1"></div>
          <div class="px-f"><label>Cada</label><input class="input px-in sm" type="number" min="1" step="1" data-n="cada_ciclos" value="1"></div>
          <button class="btn" data-okplan="${p.id}"><svg class="i" aria-hidden="true"><use href="#i-plus"/></svg>Agregar insumo</button></div>` : ''}</div>`).join('')
        || '<div class="empty">No hay planes activos.</div>'}</div>
      <div class="card px-card"><h3>Variantes por equipo</h3><p class="hint">Excepciones cuando un modelo usa otro filtro o distinto volumen de aceite. Pisan la línea del plan para ese equipo.</p>
        <div class="mt-scroll"><table class="mt-tbl"><thead><tr><th>Equipo</th><th>Plan</th><th>Insumo</th><th>Acción</th><th class="num">Cantidad</th><th class="num">Cada</th><th>Nota</th><th></th></tr></thead>
        <tbody>${ed.variantes.map((v) => `<tr data-var="${v.id}" data-plan="${v.plan_id}" data-ci="${esc(v.ci)}" data-pid="${v.producto_id}">
          <td><b>${esc(v.ci)}</b></td><td>${esc((ed.planes.find((p) => p.id === v.plan_id) || {}).nombre || `#${v.plan_id}`)}</td><td>${prodTxt(v)}</td>
          <td>${g ? `<select class="input" data-vf="accion">${ACCION.map(([k, t]) => `<option value="${k}" ${k === v.accion ? 'selected' : ''}>${t}</option>`).join('')}</select>` : (ACCION.find((a) => a[0] === v.accion) || [, v.accion])[1]}</td>
          <td class="num">${v.accion === 'DEL' ? '—' : num(v.cantidad, 'data-vf="cantidad"')}</td>
          <td class="num">${v.accion === 'DEL' ? '—' : g ? `<input class="input px-in sm" type="number" min="1" step="1" value="${v.cada_ciclos || 1}" data-vf="cada_ciclos">` : v.cada_ciclos}</td>
          <td>${g ? `<input class="input" style="min-width:180px" maxlength="300" value="${esc(v.nota || '')}" data-vf="nota">` : esc(v.nota || '')}</td>
          <td>${g ? `<button class="btn btn-sm btn-ghost" data-delvar title="Quitar"><svg class="i" aria-hidden="true"><use href="#i-trash"/></svg></button>` : ''}</td></tr>`).join('')
          || '<tr><td colspan="8" class="empty">Sin variantes.</td></tr>'}</tbody></table></div>
        ${g && ed.planes.length ? `<div class="px-add" id="px-addvar">
          <div class="px-f"><label>Equipo</label><select class="input" data-n="ci">${ed.equipos.map((ci) => `<option>${esc(ci)}</option>`).join('')}</select></div>
          <div class="px-f"><label>Plan</label><select class="input" data-n="plan">${ed.planes.map((p) => `<option value="${p.id}">${esc(p.nombre)}</option>`).join('')}</select></div>
          ${combo('var')}
          <div class="px-f"><label>Acción</label><select class="input" data-n="accion">${ACCION.map(([k, t]) => `<option value="${k}">${t}</option>`).join('')}</select></div>
          <div class="px-f"><label>Cantidad</label><input class="input px-in" type="number" min="0" step="0.5" data-n="cantidad" value="1"></div>
          <div class="px-f"><label>Cada</label><input class="input px-in sm" type="number" min="1" step="1" data-n="cada_ciclos" value="1"></div>
          <div class="px-f" style="flex:1 1 160px"><label>Nota</label><input class="input" maxlength="300" data-n="nota" placeholder="p. ej. cárter de 38 L"></div>
          <button class="btn" id="px-okvar"><svg class="i" aria-hidden="true"><use href="#i-plus"/></svg>Agregar variante</button></div>` : ''}</div>`;
    if (!g) return;
    $$('[data-combo]').forEach(enlazarCombo);
    const tras = async (fn, ok) => { try { await fn(); toast(ok); await recalcularSinPerderVista(); } catch (e) { toast(e.message, true); vistaBom(); } };
    $$('[data-lin]').forEach((el) => el.addEventListener('change', () => {
      const p = ed.planes.find((x) => String(x.id) === el.dataset.plan), l = p.lineas.find((x) => String(x.id) === el.dataset.lin);
      const body = { producto_id: l.producto_id, cantidad: l.cantidad, cada_ciclos: l.cada_ciclos }; body[el.dataset.f] = el.value;
      tras(() => enviar(`${API}/planes/${p.id}/insumos/${l.id}`, body, 'PUT'), 'Línea guardada');
    }));
    $$('[data-dellin]').forEach((b) => b.addEventListener('click', () => {
      if (!confirm('¿Quitar este insumo de la lista del plan?')) return;
      tras(() => api(`${API}/planes/${b.dataset.plan}/insumos/${b.dataset.dellin}`, { method: 'DELETE' }), 'Insumo quitado');
    }));
    $$('[data-okplan]').forEach((b) => b.addEventListener('click', () => {
      const box = st.cont.querySelector(`[data-addplan="${b.dataset.okplan}"]`);
      const pid = box.querySelector('[data-combo]').dataset.pid;
      if (!pid) { toast('Elegí un insumo del catálogo.', true); return; }
      tras(() => enviar(`${API}/planes/${b.dataset.okplan}/insumos`, { producto_id: +pid, cantidad: box.querySelector('[data-n=cantidad]').value, cada_ciclos: box.querySelector('[data-n=cada_ciclos]').value }), 'Insumo agregado');
    }));
    $$('tr[data-var]').forEach((tr) => {
      const url = `${API}/planes/${tr.dataset.plan}/equipos/${encodeURIComponent(tr.dataset.ci)}/insumos/${tr.dataset.var}`;
      tr.querySelectorAll('[data-vf]').forEach((el) => el.addEventListener('change', () => {
        const v = ed.variantes.find((x) => String(x.id) === tr.dataset.var);
        const body = { producto_id: v.producto_id, accion: v.accion, cantidad: v.cantidad ?? 1, cada_ciclos: v.cada_ciclos || 1, nota: v.nota };
        body[el.dataset.vf] = el.value;
        tras(() => enviar(url, body, 'PUT'), 'Variante guardada');
      }));
      tr.querySelector('[data-delvar]').addEventListener('click', () => { if (confirm('¿Quitar esta variante?')) tras(() => api(url, { method: 'DELETE' }), 'Variante quitada'); });
    });
    const okv = $('#px-okvar');
    if (okv) okv.addEventListener('click', () => {
      const box = $('#px-addvar'), val = (n) => box.querySelector(`[data-n=${n}]`).value;
      const pid = box.querySelector('[data-combo]').dataset.pid;
      if (!pid) { toast('Elegí un insumo del catálogo.', true); return; }
      tras(() => enviar(`${API}/planes/${val('plan')}/equipos/${encodeURIComponent(val('ci'))}/insumos`,
        { producto_id: +pid, accion: val('accion'), cantidad: val('cantidad'), cada_ciclos: val('cada_ciclos'), nota: val('nota') }), 'Variante agregada');
    });
  }
  async function recalcularSinPerderVista() {
    const y = window.scrollY;
    await recalcular();
    window.scrollTo(0, y);
  }

  // buscador del catálogo completo de Almacén (con debounce); guarda el id elegido en data-pid del contenedor
  function enlazarCombo(box) {
    const inp = box.querySelector('input'), lst = box.querySelector('.lst');
    let t = null, ops = [], idx = -1;
    const elegir = (p) => { box.dataset.pid = p.id; inp.value = `${p.codigo || ''} · ${p.descripcion}`; lst.hidden = true; };
    const pintarOps = () => {
      lst.innerHTML = ops.map((p, i) => `<div class="op ${i === idx ? 'on' : ''}" data-i="${i}"><span class="muted small" style="min-width:90px">${esc(p.codigo || '')}</span><span>${esc(p.descripcion)}</span><span class="muted small" style="margin-left:auto;white-space:nowrap">${esc(p.unidad || '')} · stock ${F(p.stock_actual)}</span></div>`).join('')
        || '<div class="op muted">Sin resultados.</div>';
      lst.hidden = false;
    };
    const buscar = async () => {
      try { ops = await api(`${API}/productos?q=${encodeURIComponent(inp.value.trim())}`); idx = -1; pintarOps(); } catch (e) { toast(e.message, true); }
    };
    inp.addEventListener('input', () => { delete box.dataset.pid; clearTimeout(t); t = setTimeout(buscar, 220); });
    inp.addEventListener('focus', () => { if (!box.dataset.pid) buscar(); });
    inp.addEventListener('keydown', (e) => {
      if (lst.hidden || !ops.length) return;
      if (e.key === 'ArrowDown') { idx = Math.min(ops.length - 1, idx + 1); pintarOps(); e.preventDefault(); }
      else if (e.key === 'ArrowUp') { idx = Math.max(0, idx - 1); pintarOps(); e.preventDefault(); }
      else if (e.key === 'Enter' && idx >= 0) { elegir(ops[idx]); e.preventDefault(); }
      else if (e.key === 'Escape') { lst.hidden = true; e.stopPropagation(); }
    });
    lst.addEventListener('mousedown', (e) => { const o = e.target.closest('[data-i]'); if (o) { e.preventDefault(); elegir(ops[+o.dataset.i]); } });
    inp.addEventListener('blur', () => setTimeout(() => { lst.hidden = true; }, 150));
  }

  // ------------------------------------------------------------------ PDF (lo genera el backend con ReportLab)
  function cerrarVisor() {
    if (st.pdfUrl) { URL.revokeObjectURL(st.pdfUrl); st.pdfUrl = null; }
    const v = st.cont && st.cont.querySelector('#px-visor'); if (v) v.innerHTML = '';
  }
  async function exportarPdf(ev) {
    const cis = seleccion();
    if (!cis.length) { toast('Elegí al menos un equipo.', true); return; }
    const b = ev.currentTarget; b.disabled = true;
    cerrarVisor();
    $('#px-visor').innerHTML = '<div class="card px-pdfbar"><span class="muted">Generando el PDF…</span></div>';
    try {
      const q = new URLSearchParams({ cis: st.sel ? cis.join(',') : '', dias: st.H, base: st.base });
      const r = await fetch(`${API}/proyeccion/informe?${q}`, { credentials: 'same-origin' });
      if (r.status === 401) { location.href = '/login'; return; }
      if (!r.ok) { let d = null; try { d = await r.json(); } catch { /* sin JSON */ } throw new Error((d && d.detail) || `Error ${r.status}`); }
      const nombre = decodeURIComponent(r.headers.get('X-Informe-Nombre') || 'PROYECCIÓN DE MANTENIMIENTO PREVENTIVO.PDF');
      const blob = await r.blob();
      st.pdfUrl = URL.createObjectURL(blob);
      $('#px-visor').innerHTML = `<div class="card px-pdfbar"><div><b>${esc(nombre)}</b> <span class="muted small">· ${(blob.size / 1024).toFixed(0)} KB</span></div>
        <div style="display:flex;gap:8px"><a class="btn btn-primary" href="${st.pdfUrl}" download="${esc(nombre)}"><svg class="i" aria-hidden="true"><use href="#i-download"/></svg>Descargar</a>
        <a class="btn" href="${st.pdfUrl}" target="_blank" rel="noopener">Abrir en pestaña</a><button class="btn btn-ghost" id="px-cerrar">Cerrar</button></div></div>
        <iframe class="px-pdf" src="${st.pdfUrl}" title="${esc(nombre)}"></iframe>`;
      $('#px-cerrar').addEventListener('click', cerrarVisor);
      $('#px-visor').scrollIntoView({ behavior: 'smooth', block: 'start' });
    } catch (e) { $('#px-visor').innerHTML = ''; toast(e.message, true); }
    finally { b.disabled = false; }
  }

  window.MtProyeccion = { pintar };
})();
