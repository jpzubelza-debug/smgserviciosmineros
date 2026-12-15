/* Operaciones › vista del Supervisor de obra. Una pantalla por hash (#panel, #partes, #actas, #actas/3, #combustible,
   #rendimiento, #indicadores, #equipos). Solo lectura: el alcance por obra y la ausencia de datos económicos los resuelve el servidor
   (supervisor_obra.py). Obra y período se comparten entre pantallas. Un dato que falta llega como null y se muestra «—». */
(function () {
  'use strict';
  const { escapeHtml: e, fmtDia, icon, pedirJson, prefs } = SMG;
  const raiz = document.getElementById('so-raiz');
  const nf = (v, dec = 0) => (v == null ? '—' : Number(v).toLocaleString('es-AR', { minimumFractionDigits: dec, maximumFractionDigits: dec }));
  const nx = (v) => (v == null ? '—' : Number(v).toLocaleString('es-AR', { maximumFractionDigits: 2 }));
  const plural = (n, uno, varios) => `${nf(n)} ${n === 1 ? uno : varios}`;

  // ---------------------------------------------------------------- fechas (texto AAAA-MM-DD, sin zona horaria)
  const iso = (d) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, '0')}-${String(d.getDate()).padStart(2, '0')}`;
  const fecha = (s) => { const [a, m, d] = s.split('-').map(Number); return new Date(a, m - 1, d); };
  const masDias = (s, n) => { const d = fecha(s); d.setDate(d.getDate() + n); return iso(d); };
  const diasEntre = (a, b) => Math.round((Date.UTC(...fechaUtc(b)) - Date.UTC(...fechaUtc(a))) / 86400000) + 1;
  const fechaUtc = (s) => { const [a, m, d] = s.split('-').map(Number); return [a, m - 1, d]; };
  const ATAJOS = {
    hoy: ['Hoy', () => { const h = iso(new Date()); return [h, h]; }],
    semana: ['Últimos 7 días', () => { const h = iso(new Date()); return [masDias(h, -6), h]; }],
    mes: ['Mes calendario', () => { const h = new Date(); return [iso(new Date(h.getFullYear(), h.getMonth(), 1)), iso(new Date(h.getFullYear(), h.getMonth() + 1, 0))]; }],
    corte: ['Del 20 al 20', () => { const h = new Date(); const m = h.getMonth() - (h.getDate() < 20 ? 1 : 0); return [iso(new Date(h.getFullYear(), m, 20)), iso(new Date(h.getFullYear(), m + 1, 20))]; }],
  };

  // ---------------------------------------------------------------- estado
  const [d0, h0] = ATAJOS.mes[1]();
  const S = { obras: [], desde: d0, hasta: h0, cc: '', datos: null, firma: '', pedido: 0, abierto: null, equipo: null, metrica: 'viajes', tipo: null, vistaCi: '',
    partes: { ci: '', estado: '', q: '', pagina: 1 }, hover: null, ...(prefs.get('so.filtros', null) || {}) };
  const guardar = () => prefs.set('so.filtros', { desde: S.desde, hasta: S.hasta, cc: S.cc });
  const nombreCc = (id) => { const o = S.obras.find((x) => x.id === Number(id)); return o ? `${o.id} — ${o.nombre}` : String(id ?? '—'); };

  const susObras = () => (S.todas ? 'las obras' : 'tus obras');

  // ---------------------------------------------------------------- piezas
  const DATO = { PRELIMINAR: ['chip-warn', 'PRELIMINAR'], VERIFICADO: ['chip-ok', 'VERIFICADO'], SIN_PARTES: ['chip-muted', 'SIN PARTES'] };
  const textoDato = (d) => (d.estado === 'PRELIMINAR' ? `${nf(d.pendientes)} de ${nf(d.partes)} partes aún sin controlar`
    : d.estado === 'VERIFICADO' ? 'Todos los partes están controlados' : 'Sin partes en lo seleccionado');
  const badge = (d) => `<span class="chip so-dato ${DATO[d.estado][0]}" data-dato="${d.estado}" title="${e(textoDato(d))}">${DATO[d.estado][1]}</span>`;
  const kpi = (t, v, u = '', nota = '') => `<div class="card kpi"><span class="kpi-label">${e(t)}</span><span class="kpi-value">${v}${u && v !== '—' ? ` <span class="so-unidad">${e(u)}</span>` : ''}</span><span class="kpi-sub">${e(nota)}</span></div>`;
  const tarjeta = (titulo, cuerpo, der = '') => `<section class="card"><div class="card-head"><h2 class="card-title">${titulo}</h2><span class="head-actions">${der}</span></div><div class="card-body">${cuerpo}</div></section>`;
  const tabla = (cols, filas, pie = '') => `<div class="table-scroll"><table class="tbl tbl-static tbl-auto"><thead><tr>${cols.map((c) => `<th scope="col" class="${c[1] || ''}">${c[0]}</th>`).join('')}</tr></thead>
    <tbody>${filas || `<tr><td colspan="${cols.length}" class="muted">Sin partes en lo seleccionado.</td></tr>`}</tbody>${pie ? `<tfoot><tr class="tot">${pie}</tr></tfoot>` : ''}</table></div>`;
  const n = (v) => `<td class="num">${v}</td>`;
  const control = (p) => (p.controlado ? '<span class="chip chip-ok">Controlado</span>' : '<span class="chip chip-warn">Pendiente</span>');
  const equipoTxt = (x) => e([x.tipo, x.descripcion].filter(Boolean).join(' '));
  const info = (t) => `<div class="callout info" style="margin:0">${icon('info')}<div>${t}</div></div>`;
  const imprimir = `<button type="button" class="btn so-noprint" data-acc="imprimir">${icon('printer')}Imprimir</button>`;

  function cabecera(titulo, sub, dato, { chips = '', acciones = '' } = {}) {
    const obra = S.cc ? nombreCc(S.cc) : S.todas ? 'Todas las obras' : S.obras.map((o) => nombreCc(o.id)).join(' · ');
    return `<div class="so-print">${dato && dato.estado === 'PRELIMINAR' ? `<b class="prelim">PRELIMINAR: ${e(textoDato(dato))}</b><br>` : ''}Obra: ${e(obra)}${dato ? ` · Período: ${fmtDia(dato.desde)} al ${fmtDia(dato.hasta)}` : ''}</div>
      <div class="page-head"><div><h1>${titulo}${chips}${dato ? badge(dato) : ''}</h1><p class="page-sub"><span>${sub}${dato ? ` ${e(textoDato(dato))}.` : ''}</span></p></div><div class="head-actions">${acciones}${imprimir}</div></div>`;
  }
  const selObra = (id) => `<label class="field so-obra">Obra<select class="select" id="${id}"><option value="">${S.todas ? 'Todas las obras' : 'Todas mis obras'}</option>${S.obras.map((o) => `<option value="${o.id}" ${String(o.id) === String(S.cc) ? 'selected' : ''}>${e(nombreCc(o.id))}</option>`).join('')}</select></label>`;
  function filtros() {
    const dias = diasEntre(S.desde, S.hasta);
    return `<div class="card so-filtros">${selObra('so-cc')}
      <label class="field">Desde<input type="date" class="input" id="so-desde" value="${S.desde}"></label>
      <label class="field">Hasta<input type="date" class="input" id="so-hasta" value="${S.hasta}"></label>
      <div class="so-atajos" role="group" aria-label="Atajos de período">${Object.entries(ATAJOS).map(([k, a]) => { const r = a[1](); return `<button type="button" class="btn" data-atajo="${k}" aria-pressed="${r[0] === S.desde && r[1] === S.hasta}">${a[0]}</button>`; }).join('')}</div>
      <span class="so-rango">${plural(dias, 'día', 'días')} · ${fmtDia(S.desde)}${dias > 1 ? ` al ${fmtDia(S.hasta)}` : ''}</span></div>`;
  }

  // Detalle parte por parte (combustible y acta)
  function detalle(partes, columna) {
    return tabla([['Fecha'], ['N.º parte'], ['Operador'], ['Horómetro', 'num'], ['Hs', 'num'], ['Km', 'num'], ['Viajes', 'num'], ['Gasoil (L)', 'num'], ['Aceite (L)', 'num'], ...(columna ? [[e(columna), 'num']] : []), ['Novedades'], ['Control']],
      partes.map((p) => `<tr><td>${fmtDia(p.fecha)}</td><td>${e(p.nro_parte)}</td><td>${e(p.operador)}${p.legajo ? ` <span class="muted">(${e(p.legajo)})</span>` : ''}</td>
        ${n(p.hs_inicio == null && p.hs_final == null ? '—' : `${nx(p.hs_inicio)} → ${nx(p.hs_final)}`)}${n(nx(p.hs))}${n(nx(p.km))}${n(nx(p.viajes))}${n(nx(p.gasoil))}${n(nx(p.aceite))}
        ${columna ? n(p.controlado ? `<b>${nx(p.cantidad)}</b>` : `<span class="muted" title="No suma hasta controlarlo">(${nx(p.cantidad)})</span>`) : ''}<td>${e(p.novedades)}</td><td>${control(p)}</td></tr>`).join(''));
  }

  // ---------------------------------------------------------------- gráfico de línea con área
  // Completa los días sin actividad (hasta hoy). Con más de 60 puntos agrupa por semana y lo avisa en el subtítulo.
  function puntosSerie(serie, campo) {
    const por = Object.fromEntries(serie.map((x) => [x.fecha, x[campo]]));
    const hoy = iso(new Date());
    const fin = S.hasta > hoy && S.desde <= hoy ? hoy : S.hasta;
    const dias = [];
    for (let f = S.desde; f <= fin; f = masDias(f, 1)) dias.push({ t: fmtDia(f).slice(0, 5), largo: fmtDia(f), v: por[f] || 0 });
    if (dias.length <= 60) return { puntos: dias, semanal: false };
    const semanas = [];
    for (let i = 0; i < dias.length; i += 7) {
      const g = dias.slice(i, i + 7);
      semanas.push({ t: g[0].t, largo: `${g[0].largo} al ${g[g.length - 1].largo}`, v: g.reduce((a, x) => a + x.v, 0) });
    }
    return { puntos: semanas, semanal: true };
  }
  function tope(max) {
    if (max <= 0) return 4;
    const p = 10 ** Math.floor(Math.log10(max));
    return [1, 1.2, 1.6, 2, 2.4, 3.2, 4, 6, 8, 10].map((k) => k * p).find((x) => x >= max);
  }
  function grafico(puntos, unidad, dec = 0) {
    const max = tope(Math.max(...puntos.map((p) => p.v)));
    const x = (i) => ((i + 0.5) / puntos.length) * 100;
    const y = (v) => 100 - (v / max) * 100;
    const linea = puntos.map((p, i) => `${x(i).toFixed(3)},${y(p.v).toFixed(3)}`);
    const cada = Math.ceil(puntos.length / 12);
    const val = (v) => `${nf(v, v % 1 ? dec || 1 : 0)} ${unidad}`;
    S.graf = { puntos, x, y, val };
    return `<div class="so-graf"><div class="so-ejey" aria-hidden="true">${[1, 0.75, 0.5, 0.25, 0].map((k) => `<span style="top:${(1 - k) * 100}%">${nx(max * k)}</span>`).join('')}</div>
      <div class="so-area"><svg viewBox="0 0 100 100" preserveAspectRatio="none" aria-hidden="true">
        <path d="M0 0H100M0 25H100M0 50H100M0 75H100M0 100H100" stroke="var(--border)" fill="none" vector-effect="non-scaling-stroke"/>
        <path d="M${x(0)},100 L${linea.join(' L')} L${x(puntos.length - 1)},100 Z" fill="var(--accent)" fill-opacity=".14"/>
        <polyline points="${linea.join(' ')}" fill="none" stroke="var(--accent)" stroke-width="2.5" stroke-linejoin="round" stroke-linecap="round" vector-effect="non-scaling-stroke"/></svg>
        <div id="so-tip" aria-hidden="true"></div>
        <div class="so-zonas" role="group" aria-label="Valores del gráfico">${puntos.map((p, i) => `<button type="button" data-punto="${i}" aria-label="${p.largo}: ${val(p.v)}"></button>`).join('')}</div></div>
      <div class="so-ejex" aria-hidden="true">${puntos.map((p, i) => (i % cada ? '' : `<span style="left:${x(i)}%">${p.t}</span>`)).join('')}</div></div>`;
  }
  function punto(i) {
    const tip = document.getElementById('so-tip');
    if (!tip || !S.graf) return;
    const p = i == null ? null : S.graf.puntos[i];
    if (!p) { tip.innerHTML = ''; return; }
    const px = S.graf.x(i), py = S.graf.y(p.v);
    tip.innerHTML = `<div class="so-guia" style="left:${px}%"></div><div class="so-punto" style="left:${px}%;top:${py}%"></div>
      <div class="so-globo" style="left:${Math.min(Math.max(px, 8), 92)}%;top:${Math.max(py, 12)}%">${p.largo} · ${S.graf.val(p.v)}</div>`;
  }

  // ---------------------------------------------------------------- pantallas
  const V = {};

  V.panel = {
    url: () => `panel?${rango()}`,
    html(d) {
      const t = d.total;
      const s = puntosSerie(d.serie, 'hs');
      return `${cabecera('Panel de obra', `Avance de ${susObras()} según los partes diarios.`, d.dato)}${filtros()}
        <div class="kpis kpis-tight">${kpi('Partes', nf(t.partes), '', plural(t.dias, 'día con actividad', 'días con actividad'))}${kpi('Sin controlar', nf(t.pendientes), '', 'pendientes de control')}
          ${kpi('Hs efectivas', nx(t.hs), '', `${nx(t.hs_disposicion)} hs a disposición`)}${kpi('Gasoil', nx(t.gasoil), 'L', t.l_h == null ? 'sin horas para el consumo' : `${nf(t.l_h, 2)} L/h`)}
          ${kpi('Km recorridos', nx(t.km), '', 'km del parte diario')}${kpi('Equipos', nf(t.equipos), '', 'con partes cargados')}</div>
        ${tarjeta('Horas efectivas', grafico(s.puntos, 'hs', 1), `<span class="muted">${s.semanal ? 'agrupado por semana' : 'por día'}</span>`)}
        ${tarjeta(S.todas ? 'Obras con partes' : 'Mis obras', tabla([['Obra'], ['Partes', 'num'], ['Sin controlar', 'num'], ['Equipos', 'num'], ['Hs efect.', 'num'], ['Km', 'num'], ['Viajes', 'num'], ['Gasoil (L)', 'num'], ['L/h', 'num']],
          d.obras.filter((o) => o.partes || !S.todas).map((o) => `<tr><td><b>${o.cc}</b> ${e(o.nombre)}</td>${n(nf(o.partes))}${n(o.pendientes ? `<span class="chip chip-warn">${nf(o.pendientes)}</span>` : '0')}${n(nf(o.equipos))}${n(nx(o.hs))}${n(nx(o.km))}${n(nx(o.viajes))}${n(nx(o.gasoil))}${n(nf(o.l_h, 2))}</tr>`).join('')))}
        ${d.sin_controlar.length ? tarjeta('Partes sin controlar', tabla([['Fecha'], ['N.º parte'], ['CI'], ['Obra'], ['Operador'], ['Hs', 'num']],
          d.sin_controlar.map((p) => `<tr><td>${fmtDia(p.fecha)}</td><td>${e(p.nro_parte)}</td><td><b>${e(p.ci)}</b></td><td>${p.cc}</td><td>${e(p.operador)}</td>${n(nx(p.hs))}</tr>`).join('')),
        d.dato.pendientes > d.sin_controlar.length ? `<span class="muted">primeros ${d.sin_controlar.length} de ${nf(d.dato.pendientes)}</span>` : '') : ''}`;
    },
  };

  // Estado actual (no depende del período): equipos cuyo último parte es de la obra, con el estado y las novedades de Mantenimiento.
  const ESTADO_EQ = { FUERA_DE_SERVICIO: ['chip-bad', 'Fuera de servicio'], FUNCIONAL: ['chip-warn', 'Funcional'], OPERATIVO: ['chip-ok', 'Operativo'] };
  const NOV = { ABIERTA: ['chip-warn', 'Abierta'], EN_OT: ['chip-accent', 'En OT'], CERRADA: ['chip-muted', 'Cerrada'] };
  const chipEq = (s) => `<span class="chip ${(ESTADO_EQ[s] || ['chip-muted'])[0]}">${e((ESTADO_EQ[s] || [, s])[1])}</span>`;
  const chipNov = (x) => `<span class="chip ${NOV[x.estado][0]}">${NOV[x.estado][1]}</span>${x.prioridad === 'URGENTE' ? ' <span class="chip chip-bad">Urgente</span>' : ''}`;
  const hace = (d) => (d == null ? '' : d === 0 ? 'hoy' : d === 1 ? 'hace 1 día' : `hace ${nf(d)} días`);
  V.equipos = {
    url: () => `equipos?cc=${S.cc || 0}`,
    html(d) {
      const t = d.total;
      const lista = d.equipos.filter((x) => !S.filtroEq || x.estado === S.filtroEq);
      const x = d.equipos.find((q) => q.ci === S.equipo);
      const pendientes = lista.flatMap((q) => q.novedades.filter((nv) => nv.estado !== 'CERRADA').map((nv) => ({ ...nv, ci: q.ci, q })));
      const novTabla = (filas, conCi) => tabla([...(conCi ? [['CI']] : []), ['Novedad'], ['Estado'], ['Reportada'], ['Días', 'num'], ['OT']],
        filas.map((nv) => `<tr>${conCi ? `<td><button type="button" class="btn-link" data-equipo="${e(nv.ci)}"><b>${e(nv.ci)}</b></button></td>` : ''}<td>${e(nv.descripcion)}${nv.resolucion ? `<br><span class="muted">${e(nv.resolucion)}</span>` : ''}</td>
          <td>${chipNov(nv)}</td><td>${fmtDia(nv.creada)}${nv.reportada_por ? ` <span class="muted">· ${e(nv.reportada_por)}</span>` : ''}${nv.confirmaciones ? ` <span class="muted">· confirmada ${plural(nv.confirmaciones, 'vez', 'veces')}</span>` : ''}</td>
          ${n(nf(nv.dias))}<td>${nv.ot ? `${e(nv.ot.numero)} <span class="muted">${e(nv.ot.estado.replace(/_/g, ' ').toLowerCase())}</span>` : '—'}</td></tr>`).join('')).replace('Sin partes en lo seleccionado.', 'Sin novedades.');
      const filtroBtn = (k, txt, cant) => `<button type="button" data-filtroeq="${k}" aria-pressed="${(S.filtroEq || '') === k}">${txt} <span class="muted">${nf(cant)}</span></button>`;
      return `${cabecera('Estado de equipos', `Equipos cuyo último parte diario es de ${susObras()}, con el estado y las novedades de Mantenimiento. Es el estado de hoy: no depende del período.`, null)}
        <div class="card so-filtros">${selObra('so-cc')}<div class="seg so-noprint" role="group" aria-label="Filtrar por estado">${filtroBtn('', 'Todos', t.equipos)}${filtroBtn('FUERA_DE_SERVICIO', 'Fuera de servicio', t.FUERA_DE_SERVICIO)}${filtroBtn('FUNCIONAL', 'Funcional', t.FUNCIONAL)}${filtroBtn('OPERATIVO', 'Operativo', t.OPERATIVO)}</div></div>
        <div class="kpis kpis-tight">${kpi('Equipos', nf(t.equipos), '', 'último parte en la obra')}${kpi('Operativos', nf(t.OPERATIVO), '', t.equipos ? `${nf(t.OPERATIVO / t.equipos * 100)} % del total` : '')}
          ${kpi('Funcionales', nf(t.FUNCIONAL), '', 'trabajan con novedad o restricción')}${kpi('Fuera de servicio', nf(t.FUERA_DE_SERVICIO), '', 'según Mantenimiento')}
          ${kpi('Novedades pendientes', nf(t.novedades_pendientes), '', t.urgentes ? `${plural(t.urgentes, 'urgente', 'urgentes')}` : 'ninguna urgente')}${kpi('OT activas', nf(t.ot_activas), '', 'órdenes de trabajo en curso')}</div>
        ${tarjeta(plural(lista.length, 'equipo', 'equipos'), tabla([['CI'], ['Equipo'], ['Obra'], ['Estado'], ['Último parte'], ['Novedades', 'num'], ['OT', 'num']],
          lista.map((q) => `<tr class="so-fila" data-equipo="${e(q.ci)}" aria-selected="${q.ci === S.equipo}"><td><button type="button" class="btn-link" aria-label="Ver novedades de ${e(q.ci)}"><b>${e(q.ci)}</b></button></td><td>${equipoTxt(q)}</td><td>${q.cc}</td>
            <td>${chipEq(q.estado)}${q.estado_desde ? ` <span class="muted">${hace(q.dias_estado)}</span>` : ''}${q.estado_motivo && q.estado !== 'OPERATIVO' ? `<br><span class="muted">${e(q.estado_motivo)}</span>` : ''}${q.ubicacion_manual ? `<br><span class="chip chip-muted" title="Ubicación cargada en Mantenimiento">En ${e(q.ubicacion_manual)}</span>` : ''}</td>
            <td>${fmtDia(q.ultimo_parte.fecha)} <span class="muted">${hace(q.dias_sin_parte)}</span></td>${n(q.novedades_pendientes ? `<span class="chip chip-warn">${nf(q.novedades_pendientes)}</span>` : '0')}${n(nf(q.ot_activas))}</tr>`).join('')).replace('Sin partes en lo seleccionado.', `Ningún equipo tiene su último parte en ${susObras()}.`),
          '<span class="muted">Elegí un equipo para ver su detalle</span>')}
        ${x ? tarjeta(`${e(x.ci)} — ${equipoTxt(x)}`, `<div class="so-dos"><ul class="so-lista">
            <li>Estado${chipEq(x.estado)}<span class="so-val">${x.estado_desde ? `desde ${fmtDia(x.estado_desde)}` : ''}</span></li>
            ${x.estado_motivo ? `<li>Motivo<span class="so-val">${e(x.estado_motivo)}</span></li>` : ''}
            ${x.ubicacion_manual ? `<li>Ubicación en Mantenimiento<span class="so-val">${e(x.ubicacion_manual)}${x.ubicacion_desde ? ` · ${fmtDia(x.ubicacion_desde)}` : ''}</span></li>` : ''}
            <li>Obra del último parte<span class="so-val">${x.cc} ${e(x.obra)}</span></li></ul>
          <ul class="so-lista"><li>Último parte<span class="so-val">${fmtDia(x.ultimo_parte.fecha)} · N.º ${e(x.ultimo_parte.nro_parte)} ${control(x.ultimo_parte)}</span></li>
            <li>Operador<span class="so-val">${e(x.ultimo_parte.operador) || '—'}</span></li>
            <li>Horómetro / km<span class="so-val">${nx(x.ultimo_parte.hs_final)} hs · ${nx(x.ultimo_parte.km_final)} km</span></li>
            <li>Novedad escrita en el parte<span class="so-val">${e(x.ultimo_parte.novedades) || '—'}</span></li></ul></div>
          <h3 style="margin:var(--s4) 0 var(--s2)">Novedades de Mantenimiento <span class="muted">(pendientes y cerradas en los últimos ${nf(d.cerradas_dias)} días)</span></h3>${novTabla(x.novedades, false)}`,
          `<button type="button" class="btn btn-sm so-noprint" data-acc="cerrar-equipo">Cerrar</button>`) : ''}
        ${tarjeta(`Novedades pendientes${S.filtroEq ? ` (${(ESTADO_EQ[S.filtroEq] || [, ''])[1].toLowerCase()})` : ''}`, novTabla(pendientes, true))}`;
    },
  };

  V.partes = {
    url: () => `partes?${rango()}&${new URLSearchParams(S.partes)}`,
    html(d) {
      const f = S.partes;
      const op = (v, t, sel) => `<option value="${e(v)}" ${v === sel ? 'selected' : ''}>${e(t)}</option>`;
      return `${cabecera('Partes diarios', `Todos los partes de ${susObras()}, controlados y pendientes.`, d.dato)}${filtros()}
        <div class="card so-filtros"><label class="field">Equipo<select class="select" data-pf="ci">${op('', 'Todos', f.ci)}${d.equipos.map((c) => op(c, c, f.ci)).join('')}</select></label>
          <label class="field">Control<select class="select" data-pf="estado">${op('', 'Todos', f.estado)}${op('controlados', 'Controlados', f.estado)}${op('pendientes', 'Pendientes', f.estado)}</select></label>
          <label class="field so-obra">Buscar<input type="search" class="input" data-pf="q" value="${e(f.q)}" placeholder="N.º de parte, operador, trabajo o novedad"></label></div>
        ${tarjeta(plural(d.total.partes, 'parte', 'partes'), tabla([['Fecha'], ['N.º parte'], ['CI'], ['Obra'], ['Turno'], ['Operador'], ['Trabajos'], ['Hs', 'num'], ['Km', 'num'], ['Viajes', 'num'], ['Gasoil (L)', 'num'], ['Novedades'], ['Control'], ['Foto']],
          d.partes.map((p) => `<tr><td>${fmtDia(p.fecha)}</td><td>${e(p.nro_parte)}</td><td><b>${e(p.ci)}</b></td><td>${p.cc}</td><td>${e(p.turno)}</td><td>${e(p.operador)}</td><td>${e(p.trabajos)}</td>${n(nx(p.hs))}${n(nx(p.km))}${n(nx(p.viajes))}${n(nx(p.gasoil))}<td>${e(p.novedades)}</td><td>${control(p)}</td>
            <td>${p.foto ? `<a href="/api/obra/partes/${p.id}/foto" target="_blank" rel="noopener" aria-label="Foto del parte ${e(p.nro_parte)}">${icon('image')}</a>` : ''}</td></tr>`).join(''),
          d.partes.length ? `<td colspan="7">Total de ${plural(d.total.partes, 'parte', 'partes')}</td>${n(nx(d.total.hs))}${n(nx(d.total.km))}${n(nx(d.total.viajes))}${n(nx(d.total.gasoil))}<td colspan="3"></td>` : '')
          + (d.paginas > 1 ? `<div class="pager so-noprint"><button type="button" class="btn btn-sm" data-pag="${d.pagina - 1}" ${d.pagina <= 1 ? 'disabled' : ''}>Anterior</button><span>Página ${d.pagina} de ${d.paginas}</span><button type="button" class="btn btn-sm" data-pag="${d.pagina + 1}" ${d.pagina >= d.paginas ? 'disabled' : ''}>Siguiente</button></div>` : ''))}`;
    },
  };

  const ESTADO = { BORRADOR: '<span class="chip">Borrador</span>', CERRADA: '<span class="chip chip-accent">Cerrada</span>' };
  V.actas = {
    url: () => 'actas',
    html(d) {
      return `${cabecera('Actas de medición', `Actas que incluyen equipos de ${susObras()}. Solo lectura.`, null)}
        ${tarjeta(plural(d.actas.length, 'acta', 'actas'), d.actas.length ? tabla([['Acta'], ['Cliente'], ['Orden de compra'], ['Período'], ['Equipos', 'num'], ['Partes', 'num'], ['Estado'], ['Dato']],
          d.actas.map((a) => `<tr class="so-fila" data-ir="actas/${a.id}"><td><a href="#actas/${a.id}"><b>N.º ${a.numero}</b></a></td><td>${e(a.cliente)}</td><td>${e(a.orden_compra)}</td><td>${fmtDia(a.desde)} al ${fmtDia(a.hasta)}</td>${n(nf(a.equipos))}${n(nf(a.dato.partes))}<td>${ESTADO[a.estado]}</td><td>${badge(a.dato)}</td></tr>`).join(''))
          : `<p class="muted">Todavía no hay actas con equipos de ${susObras()}.</p>`)}`;
    },
  };
  V.acta = {
    url: (id) => `actas/${id}?cc=${S.cc || 0}`,
    html(a) {
      const t = a.total;
      const hayPend = a.equipos.some((x) => x.partes_pendientes);
      const cc = (x) => x.ccs.map((c) => `${c.id} · ${e(c.nombre)}`).join('<br>');
      return `<a class="back-link so-noprint" href="#actas">${icon('left', 'i-sm')}Actas de medición</a>
        ${cabecera(`Acta N.º ${a.numero}`, `${[a.cliente, a.obra, a.orden_compra && `OC ${a.orden_compra}`].filter(Boolean).map(e).join(' · ')} · Período ${fmtDia(a.desde)} al ${fmtDia(a.hasta)}.`, a.dato,
          { chips: `${ESTADO[a.estado]}<span class="chip chip-muted">Solo lectura</span>`, acciones: `<button type="button" class="btn so-noprint" data-periodo="partes">Ver partes del período</button><button type="button" class="btn so-noprint" data-periodo="combustible">Combustible de la obra</button>` })}
        ${info(a.estado === 'CERRADA' ? 'Acta cerrada: las cantidades son las que quedaron guardadas al cerrarla.' : 'Las cantidades se calculan en vivo desde los partes diarios. Los indicadores incluyen todos los partes; la cantidad a certificar, solo los controlados.')}
        <div class="card so-filtros">${selObra('so-cc')}${S.todas ? '' : `<div class="so-atajos" aria-label="Obras asignadas"><span class="muted">Obras asignadas</span>${S.obras.map((o) => `<span class="chip">CC ${o.id}</span>`).join('')}</div>`}</div>
        <div class="kpis kpis-tight">${kpi('Partes', nf(a.dato.partes), '', plural(t.dias, 'día con actividad', 'días con actividad'))}${kpi('Hs efectivas', nx(t.hs), '', `${nx(t.hs_disposicion)} hs a disposición`)}
          ${kpi('Gasoil', nx(t.gasoil), 'L', `${nx(t.aceite)} L de aceite`)}${kpi('Consumo medio', nf(t.l_h, 2), 'L/h', 'sobre hs efectivas')}${kpi('Km recorridos', nx(t.km), '', 'km del parte diario')}${kpi('Equipos', nf(t.equipos), '', `${nf(t.con_partes)} con partes cargados`)}</div>
        ${tarjeta('Equipos del acta', tabla([['CI'], ['Equipo'], ['Centro de costos'], ['Ítem de la OC'], ['Partes', 'num'], ...(hayPend ? [['Sin controlar', 'num']] : []), ['Cantidad', 'num']],
          a.equipos.map((x) => `<tr><td><b>${e(x.ci)}</b></td><td>${equipoTxt(x)}</td><td>${cc(x)}</td><td>${x.item ? `${e(x.item)}${x.unidad ? ` (${e(x.unidad)})` : ''}` : '<span class="muted">Sin ítem: no se certifica</span>'}</td>${n(nf(x.partes))}
            ${hayPend ? n(x.partes_pendientes ? `${nf(x.partes_pendientes)} <span class="muted">(${nx(x.cantidad_pendiente)})</span>` : '0') : ''}${n(x.partes ? `<b>${nx(x.cantidad)}</b> <span class="muted">${e(x.columna)}</span>` : '—')}</tr>`).join(''),
          `<td colspan="4">Cantidad a certificar <span class="muted">(equipos con ítem de la OC)</span></td>${n(nf(a.dato.partes))}${hayPend ? n(`${nf(a.dato.pendientes)} (${nx(a.cantidad_pendiente)})`) : ''}<td class="num" id="so-certificar">${nx(a.cantidad_certificar)}</td>`),
        '<span class="muted">Cantidad = suma de los partes controlados</span>')}
        ${tarjeta('Detalle de partes por equipo', a.equipos.map((x) => `<details class="card card-fold" data-det="${e(x.ci)}" style="margin-bottom:8px" ${S.abierto === x.ci ? 'open' : ''}><summary class="card-head" style="padding-bottom:12px"><span><b>${e(x.ci)}</b> ${equipoTxt(x)} · ${plural(x.partes, 'parte', 'partes')} · <b>${nx(x.cantidad)}</b> ${e(x.columna)}</span>${icon('chevron-down', 'i-sm fold-ico')}</summary>${detalle(x.detalle, x.columna)}</details>`).join('') || '<p class="muted">Sin equipos de esta obra en el acta.</p>')}`;
    },
  };

  V.combustible = {
    url: () => `combustible?${rango()}`,
    html(d) {
      const t = d.total;
      const clave = (x) => `${x.ci}|${x.cc}`;
      const sel = d.equipos.find((x) => clave(x) === S.equipo);
      const prom = d.promedios.map((p) => `CC ${p.cc}: ${nf(p.l_h, 2)} L/h`).join(' · ');
      const desvios = d.equipos.slice().sort((a, b) => Math.abs(b.desvio || 0) - Math.abs(a.desvio || 0));
      const parte = (x) => (x.gasoil && t.gasoil ? `${nf(x.gasoil / t.gasoil * 100, 1)} %` : '—');   // proporción sobre los litros de lo que se está mirando
      const porLitros = d.equipos.slice().sort((a, b) => b.gasoil - a.gasoil);
      const quienes = (l) => (l.length ? (l.length <= 3 ? l.join(', ') : `${l.length} equipos`) : 'sin cargas');
      return `${cabecera('Consumo de combustible', `Litros, horómetro y kilometraje de los partes diarios de ${susObras()}, sin valorización.`, d.dato)}${filtros()}
        <div class="kpis kpis-tight">${kpi('Gasoil', nx(t.gasoil), 'L', plural(t.partes, 'parte', 'partes'))}${kpi('Aceite', nx(t.aceite), 'L', quienes(t.con_aceite))}${kpi('Consumo medio', nf(t.l_h, 2), 'L/h', 'sobre hs efectivas')}
          ${kpi('Hs efectivas', nx(t.hs), '', plural(d.dato.dias, 'día', 'días'))}${kpi('Km recorridos', nx(t.km), '', quienes(t.con_km))}${kpi('Equipos', `${nf(t.con_gasoil.length)} <span class="so-unidad">/ ${nf(t.equipos)}</span>`, '', 'con gasoil cargado')}</div>
        ${tarjeta('Consumo por equipo', tabla([['CI'], ['Equipo'], ['Obra'], ['Partes', 'num'], ['Hs efect.', 'num'], ['Km', 'num'], ['Gasoil (L)', 'num'], ['% del gasoil', 'num'], ['Aceite (L)', 'num'], ['L/h', 'num'], ['L/100 km', 'num']],
          porLitros.map((x) => `<tr class="so-fila" data-equipo="${e(clave(x))}" aria-selected="${clave(x) === S.equipo}"><td><button type="button" class="btn-link" aria-label="Ver cargas de ${e(x.ci)}"><b>${e(x.ci)}</b></button></td><td>${equipoTxt(x)}</td><td>${x.cc}</td>${n(nf(x.partes))}${n(nx(x.hs))}${n(nx(x.km))}${n(nx(x.gasoil))}${n(parte(x))}${n(nx(x.aceite))}${n(nf(x.l_h, 2))}${n(nf(x.l_100km, 1))}</tr>`).join(''),
          d.equipos.length ? `<td>Total</td><td>${plural(t.equipos, 'equipo', 'equipos')}</td><td></td>${n(nf(t.partes))}${n(nx(t.hs))}${n(nx(t.km))}${n(nx(t.gasoil))}${n(t.gasoil ? '100 %' : '—')}${n(nx(t.aceite))}${n(nf(t.l_h, 2))}${n('—')}` : ''), '<span class="muted">% del gasoil = litros del equipo ÷ litros totales del período y la obra elegidos</span>')}
        ${tarjeta('Desvíos de consumo', `<p class="muted" style="margin-top:0">Cada equipo contra el promedio de su obra${prom ? ` (${prom})` : ''}.</p><ul class="so-lista">${desvios.map((x) => `<li><b>${e(x.ci)}</b><span class="muted">${equipoTxt(x)} · CC ${x.cc} · ${x.l_h == null ? 'sin horas o gasoil' : `${nf(x.l_h, 2)} L/h`}</span><span class="so-val">${x.desvio == null ? '—' : `${x.desvio > 0 ? '+' : ''}${nf(x.desvio)} %`}</span></li>`).join('') || '<li class="muted">Sin equipos.</li>'}</ul>`)}
        ${tarjeta(`Detalle por parte${sel ? ` — ${e(sel.ci)} · CC ${sel.cc}` : ''}`, sel ? detalle(sel.detalle) : '<p class="muted">Elegí un equipo de la tabla para ver sus cargas parte por parte.</p>')}`;
    },
  };

  V.rendimiento = {
    url: () => `rendimiento?${rango()}`,
    html(d) {
      const t = d.total;
      const cab = `${cabecera('Rendimiento de transporte', 'Viajes de los partes diarios convertidos a volumen y tonelaje según la capacidad de cada equipo.', d.dato)}${filtros()}`;
      if (!d.equipos.length) return `${cab}<div class="card empty-state"><p>No hay partes de equipos de transporte en lo seleccionado.</p></div>`;
      const x = d.equipos.find((q) => q.ci === S.equipo) || d.equipos[0];
      const unDia = S.desde === S.hasta;
      const conM3 = x.capacidad_m3 != null;
      const m3 = S.metrica === 'm3' && conM3;
      const s = puntosSerie(x.serie, m3 ? 'm3' : 'viajes');
      const unidad = m3 ? 'm³' : 'viajes';
      const cap = [conM3 && `${nx(x.capacidad_m3)} m³`, x.capacidad_tn != null && `${nx(x.capacidad_tn)} t`].filter(Boolean).join(' · ');
      const suma = s.puntos.reduce((a, p) => a + p.v, 0);
      const sub = unDia ? `total del día ${nx(suma)} ${unidad}`
        : `${s.semanal ? 'agrupado por semana · ' : ''}promedio ${x.dias_viajes ? nf(suma / x.dias_viajes, 1) : '—'} ${unidad}/día con actividad`;
      const por = (v, u) => (v == null ? 'falta la capacidad' : `${nx(x.viajes)} × ${nx(u)}${x.factor_llenado !== 1 ? ` × ${nx(x.factor_llenado)}` : ''}`);
      const maxVol = Math.max(...d.equipos.map((q) => q.volumen || 0));
      return `${cab}
        ${t.sin_volumen.length ? `<div class="callout warn" style="margin:0">${icon('alert')}<div>Falta la capacidad en m³ de ${e(t.sin_volumen.join(', '))}: su volumen no se puede calcular y no entra en los totales. Pedile a Administración que la cargue en Vehículos.</div></div>` : ''}
        <div class="card so-ficha"><b>${e(x.ci)}</b><span>${equipoTxt(x)} · CC ${x.ccs.join(', ')}</span><span class="so-der"><span class="muted">Capacidad de caja</span><span class="chip">${cap || '—'}</span></span></div>
        <div class="kpis kpis-tight">${kpi('Viajes', nx(x.viajes), '', plural(x.dias_viajes, 'día con actividad', 'días con actividad'))}${kpi('Volumen', nx(x.volumen), 'm³', por(x.volumen, x.capacidad_m3))}
          ${kpi('Tonelaje', nx(x.tonelaje), 't', x.tonelaje == null ? 'falta la carga útil' : `${nx(x.viajes)} × ${nx(x.capacidad_tn)}`)}${unDia ? kpi('Viajes del día', nx(x.viajes), '', 'total del día') : kpi('Viajes / día', nf(x.viajes_dia, 1), '', `máximo ${nx(x.viajes_max)}`)}
          ${kpi('Rendimiento', nf(x.m3_h, 1), 'm³/h', `${nx(x.hs)} hs efectivas`)}${kpi('Gasoil / m³', nf(x.l_m3, 2), 'L', `${nx(x.gasoil)} L cargados`)}</div>
        ${tarjeta(`Producción diaria — ${e(x.ci)}`, grafico(s.puntos, unidad, 1), `<span class="muted" id="so-sub">${sub}</span><span class="seg so-noprint" role="group" aria-label="Unidad del gráfico"><button type="button" data-metrica="viajes" aria-pressed="${!m3}">Viajes</button><button type="button" data-metrica="m3" aria-pressed="${m3}" ${conM3 ? '' : 'disabled title="Falta la capacidad del equipo"'}>m³</button></span>`)}
        ${tarjeta('Rendimiento por equipo de transporte', tabla([['CI'], ['Equipo'], ['Capacidad', 'num'], ['Viajes', 'num'], ['Volumen (m³)', 'num'], ['Tonelaje (t)', 'num'], ['Hs efect.', 'num'], ['m³/h', 'num'], ['L/m³', 'num']],
          d.equipos.map((q) => `<tr class="so-fila" data-equipo="${e(q.ci)}" aria-selected="${q.ci === x.ci}"><td><button type="button" class="btn-link" aria-label="Ver ${e(q.ci)}"><b>${e(q.ci)}</b></button></td><td>${equipoTxt(q)}</td>${n(q.capacidad_m3 == null ? '—' : `${nx(q.capacidad_m3)} m³`)}${n(nx(q.viajes))}${n(nx(q.volumen))}${n(nx(q.tonelaje))}${n(nx(q.hs))}${n(nf(q.m3_h, 1))}${n(nf(q.l_m3, 2))}</tr>`).join(''),
          `<td>Total</td><td>${plural(t.equipos, 'equipo', 'equipos')}</td>${n('—')}${n(nx(t.viajes))}${n(nx(t.volumen))}${n(nx(t.tonelaje))}${n(nx(t.hs))}${n(nf(t.m3_h, 1))}${n(nf(t.l_m3, 2))}`))}
        ${tarjeta('Volumen transportado por equipo', d.equipos.map((q) => `<div class="so-barra"><b>${e(q.ci)}</b><div><i style="width:${maxVol && q.volumen ? (q.volumen / maxVol) * 100 : 0}%"></i></div><span>${q.volumen == null ? '—' : q.volumen ? `${nx(q.volumen)} m³` : 'sin viajes'}</span></div>`).join(''))}`;
    },
  };

  V.indicadores = {
    url: () => `indicadores?${rango()}`,
    html(d) {
      const cab = `${cabecera('Indicadores por tipo de equipo', 'Los equipos de capacidad se miden por ciclos; los de movimiento de suelo, por horas.', d.dato)}${filtros()}`;
      if (!d.tipos.length) return `${cab}<div class="card empty-state"><p>No hay partes en lo seleccionado.</p></div>`;
      const t = d.tipos.find((x) => x.tipo === S.tipo) || d.tipos[0];
      const v = t.vistas.find((x) => x.ci === S.vistaCi) || t.vistas[0];
      const lista = (l, vacio) => `<ul class="so-lista">${l.map((x) => `<li>${e(x)}</li>`).join('') || `<li class="muted">${vacio}</li>`}</ul>`;
      return `${cab}<div class="seg seg-lg" role="group" aria-label="Tipo de equipo">${d.tipos.map((x) => `<button type="button" data-tipo="${e(x.tipo)}" aria-pressed="${x === t}">${e(x.tipo)}</button>`).join('')}</div>
        <div class="card so-ficha"><label class="field">Equipo<select class="select" id="so-vista">${t.vistas.map((x) => `<option value="${e(x.ci)}" ${x === v ? 'selected' : ''}>${x.ci ? `${e(x.ci)} · ${e(x.descripcion)}` : `Todos (${e(x.descripcion)})`}</option>`).join('')}</select></label>
          ${v.capacidad.length ? `<span class="so-der"><span class="muted">Parámetro de capacidad</span>${v.capacidad.map((c) => `<span class="chip ${c.valor == null ? 'chip-warn' : ''}">${e(c.nombre)} ${c.valor == null ? '— a cargar' : `${nx(c.valor)} ${e(c.unidad)}`}</span>`).join('')}</span>` : ''}</div>
        <div class="kpis kpis-tight">${v.kpis.map((k) => kpi(k.titulo, nf(k.valor, k.dec), k.unidad, k.nota)).join('')}</div>
        <div class="so-dos">${tarjeta('Cómo se calcula', lista(v.calculo, ''))}${tarjeta('Datos que hay que agregar', lista(v.falta, 'Nada: están todos los datos.'))}</div>`;
    },
  };

  // ---------------------------------------------------------------- carga y refresco
  const rango = () => new URLSearchParams({ desde: S.desde, hasta: S.hasta, cc: S.cc || 0 }).toString();
  function ruta() {
    const [v, id] = location.hash.replace(/^#\/?/, '').split('/');
    if (v === 'actas' && /^\d+$/.test(id || '')) return ['acta', id];
    return [V[v] && v !== 'acta' ? v : 'panel', ''];
  }
  function pintar() {
    const activo = document.activeElement;
    const sel = activo && raiz.contains(activo) ? (activo.id ? `#${activo.id}` : ['data-pf', 'data-filtroeq', 'data-atajo', 'data-metrica', 'data-tipo', 'data-punto'].filter((a) => activo.hasAttribute(a)).map((a) => `[${a}="${CSS.escape(activo.getAttribute(a))}"]`)[0]) : '';
    const caret = activo && activo.type === 'search' ? activo.selectionStart : null;
    S.graf = null;
    raiz.innerHTML = V[S.vista].html(S.datos);
    const foco = sel && raiz.querySelector(sel);   // repintar no le saca el foco a quien navega con teclado
    if (foco) { foco.focus({ preventScroll: true }); if (caret != null) foco.setSelectionRange(caret, caret); }
  }
  // silencioso: refresco automático; solo repinta si cambió algo.
  async function cargar(silencioso = false) {
    const [vista, id] = ruta();
    const pedido = ++S.pedido;
    if (!silencioso) raiz.setAttribute('aria-busy', 'true');
    try {
      const datos = await pedirJson(`/api/obra/${V[vista].url(id)}`);
      if (pedido !== S.pedido) return;   // ya se pidió otra cosa
      const firma = JSON.stringify(datos);
      if (silencioso && vista === S.vista && firma === S.firma) return;
      Object.assign(S, { vista, datos, firma });
      pintar();
    } catch (err) {
      if (pedido !== S.pedido || silencioso) return;
      S.datos = null;
      raiz.innerHTML = `<div class="page-head"><h1>Mis obras</h1></div>${['acta', 'actas'].includes(vista) ? '<a class="back-link" href="#actas">Actas de medición</a>' : filtros()}<div class="callout bad" role="alert">${icon('alert')}<div>${e(err.message)}</div></div>`;
    } finally { if (pedido === S.pedido) raiz.removeAttribute('aria-busy'); }
  }
  function cambiarFiltro(cambios) {
    Object.assign(S, cambios);
    S.partes.pagina = 1;
    guardar();
    cargar();
  }

  // ---------------------------------------------------------------- eventos
  let espera;
  raiz.addEventListener('change', (ev) => {
    const t = ev.target;
    if (t.id === 'so-cc') cambiarFiltro({ cc: t.value });
    else if (t.id === 'so-desde' || t.id === 'so-hasta') {   // al tipear, el navegador avisa en cada dígito: se espera a que termine
      clearTimeout(espera);
      if (t.value < '2000' || t.value > '2100') return;
      const v = t.value;
      const desde = t.id === 'so-desde';
      espera = setTimeout(() => cambiarFiltro(desde ? { desde: v, hasta: v > S.hasta ? v : S.hasta } : { hasta: v, desde: v < S.desde ? v : S.desde }), 600);
    }
    else if (t.id === 'so-vista') { S.vistaCi = t.value; pintar(); }
    else if (t.dataset.pf && t.dataset.pf !== 'q') { S.partes[t.dataset.pf] = t.value; S.partes.pagina = 1; cargar(); }
  });
  raiz.addEventListener('input', (ev) => {
    if (ev.target.dataset.pf !== 'q') return;
    S.partes.q = ev.target.value;
    S.partes.pagina = 1;
    clearTimeout(espera);
    espera = setTimeout(() => cargar(), 300);
  });
  raiz.addEventListener('click', (ev) => {
    const b = ev.target.closest('[data-filtroeq],[data-atajo],[data-metrica],[data-tipo],[data-pag],[data-punto],[data-periodo],[data-acc],[data-equipo],[data-ir]');
    if (!b) return;
    const d = b.dataset;
    if (d.filtroeq != null) { S.filtroEq = d.filtroeq; pintar(); }
    else if (d.acc === 'cerrar-equipo') { S.equipo = null; pintar(); }
    else if (d.atajo) { const [desde, hasta] = ATAJOS[d.atajo][1](); cambiarFiltro({ desde, hasta }); }
    else if (d.metrica) { S.metrica = d.metrica; pintar(); }
    else if (d.tipo) { S.tipo = d.tipo; S.vistaCi = ''; pintar(); }
    else if (d.pag) { S.partes.pagina = Number(d.pag); cargar(); }
    else if (d.punto) punto(Number(d.punto));
    else if (d.periodo) { S.desde = S.datos.desde; S.hasta = S.datos.hasta; S.partes = { ci: '', estado: '', q: '', pagina: 1 }; guardar(); location.hash = d.periodo; }
    else if (d.acc === 'imprimir') window.print();
    else if (d.equipo) { S.equipo = d.equipo; pintar(); const f = raiz.querySelector(`[data-equipo="${CSS.escape(d.equipo)}"] button`); if (f) f.focus({ preventScroll: true }); }
    else if (d.ir && !ev.target.closest('a')) location.hash = d.ir;
  });
  raiz.addEventListener('toggle', (ev) => { const c = ev.target.dataset.det; if (c) S.abierto = ev.target.open ? c : (S.abierto === c ? null : S.abierto); }, true);
  const marcar = (ev) => { const b = ev.target.closest('[data-punto]'); if (b) punto(Number(b.dataset.punto)); };
  raiz.addEventListener('mouseover', marcar);
  raiz.addEventListener('focusin', marcar);
  raiz.addEventListener('mouseout', (ev) => { if (ev.target.closest('.so-zonas') && !(ev.relatedTarget && ev.relatedTarget.closest && ev.relatedTarget.closest('.so-zonas'))) punto(null); });
  raiz.addEventListener('focusout', (ev) => { if (ev.target.closest('.so-zonas')) punto(null); });
  window.addEventListener('hashchange', () => { S.equipo = null; S.abierto = null; cargar(); window.scrollTo(0, 0); });
  // Si en Administración controlan un parte, el estado del dato cambia solo: cada minuto y al volver a la pestaña.
  setInterval(() => { if (!document.hidden && S.datos) cargar(true); }, 60000);
  document.addEventListener('visibilitychange', () => { if (!document.hidden && S.datos) cargar(true); });

  (async () => {
    try {
      Object.assign(S, await pedirJson('/api/obra/contexto'));   // obras y todas (administrador)
      if (S.cc && !S.obras.some((o) => String(o.id) === String(S.cc))) S.cc = '';
      if (!S.obras.length) {
        raiz.innerHTML = '<div class="page-head"><h1>Mis obras</h1></div><div class="card empty-state"><p>Tu usuario todavía no tiene obras asignadas. Pedile a Administración que te las asigne.</p></div>';
        return;
      }
      if (!location.hash) { history.replaceState(null, '', '#panel'); SMG.navegacion([]); }
      await cargar();
    } catch (err) { raiz.innerHTML = `<div class="callout bad" role="alert">${icon('alert')}<div>${e(err.message)}</div></div>`; }
  })();
})();
