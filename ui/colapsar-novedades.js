/* colapsar-novedades.js
 * Oculta las listas de novedades y deja un encabezado desplegable con el total.
 * Secciones: #mt-pend (Novedades del equipo) y #mt-mias (Mis novedades).
 * No toca el render de la app: observa el DOM y vuelve a aplicarse solo.
 */
(function () {
  'use strict';

  var SECCIONES = [
    { id: 'mt-pend', titulo: 'Novedades del equipo', tomarAyuda: true },
    { id: 'mt-mias', titulo: 'Novedades que cargué', tomarAyuda: false }
  ];

  var abierto = {};        // estado por seccion; arranca cerrado
  var trabajando = false;
  var observador = null;

  /* ---------- estilos ---------- */
  function estilos() {
    if (document.getElementById('nov-col-css')) return;
    var st = document.createElement('style');
    st.id = 'nov-col-css';
    st.textContent = [
      '.nov-barra{display:flex;align-items:center;gap:8px;width:100%;margin:10px 0;',
      'padding:10px 12px;background:#18243f;color:#e7edf6;border:1.25px solid #263452;',
      'border-radius:13px;font:inherit;font-size:15px;text-align:left;cursor:pointer}',
      '.nov-barra:hover{background:#1d2a49}',
      '.nov-barra .nov-flecha{flex:0 0 auto;opacity:.75;font-size:12px;line-height:1}',
      '.nov-barra .nov-txt{flex:1 1 auto;font-weight:600}',
      '.nov-barra .nov-num{flex:0 0 auto;min-width:24px;padding:1px 8px;border-radius:999px;',
      'background:#2a3a63;font-variant-numeric:tabular-nums;font-weight:700;font-size:13px;text-align:center}',
      '.nov-barra .nov-acc{flex:0 0 auto;opacity:.7;font-size:13px}',
      '.nov-caja[hidden]{display:none}'
    ].join('');
    document.head.appendChild(st);
  }

  /* ---------- pintar el encabezado ---------- */
  function pintar(sec, barra, caja) {
    var n = caja.querySelectorAll('.parte').length;
    var ab = !!abierto[sec.id];

    caja.hidden = !ab;
    barra.setAttribute('aria-expanded', ab ? 'true' : 'false');

    var accion = ab ? 'Ocultar' : (n === 1 ? 'Ver' : 'Ver todas');
    barra.textContent = '';
    [['nov-flecha', ab ? '▾' : '▸'],
     ['nov-txt', sec.titulo],
     ['nov-num', String(n)],
     ['nov-acc', accion]].forEach(function (par) {
      var sp = document.createElement('span');
      sp.className = par[0];
      sp.textContent = par[1];
      barra.appendChild(sp);
    });
  }

  /* ---------- aplicar a una seccion ---------- */
  function aplicar(sec) {
    var cont = document.getElementById(sec.id);
    if (!cont) return;

    var sueltas = Array.prototype.filter.call(cont.children, function (e) {
      return e.classList && e.classList.contains('parte');
    });

    var caja = hijoDirecto(cont, 'nov-caja');
    var barra = hijoDirecto(cont, 'nov-barra');

    // sin novedades: limpiar lo que haya quedado
    if (!sueltas.length) {
      if (caja && !caja.querySelector('.parte')) {
        if (barra) barra.remove();
        caja.remove();
      } else if (caja) {
        pintar(sec, barra, caja);
      }
      return;
    }

    if (!caja) {
      caja = document.createElement('div');
      caja.className = 'nov-caja';
    }
    if (!barra) {
      barra = document.createElement('button');
      barra.type = 'button';
      barra.className = 'nov-barra';
      barra.addEventListener('click', function () {
        abierto[sec.id] = !abierto[sec.id];
        pintar(sec, barra, caja);
      });
    }

    // punto de insercion: la ayuda previa a la lista, si la hay
    var ancla = sueltas[0];
    var ayuda = null;
    if (sec.tomarAyuda) {
      var prev = ancla.previousElementSibling;
      if (prev && prev.tagName === 'P' && prev.classList.contains('help')) {
        ayuda = prev;
        ancla = prev;
      }
    }

    cont.insertBefore(barra, ancla);
    cont.insertBefore(caja, ancla);
    if (ayuda) caja.appendChild(ayuda);
    sueltas.forEach(function (p) { caja.appendChild(p); });

    pintar(sec, barra, caja);
  }

  function hijoDirecto(cont, clase) {
    for (var i = 0; i < cont.children.length; i++) {
      if (cont.children[i].classList && cont.children[i].classList.contains(clase)) {
        return cont.children[i];
      }
    }
    return null;
  }

  /* ---------- ciclo ---------- */
  function correr() {
    if (trabajando) return;
    trabajando = true;
    estilos();
    try {
      SECCIONES.forEach(aplicar);
    } finally {
      if (observador) observador.takeRecords();  // ignorar mis propios cambios
      trabajando = false;
    }
  }

  function arrancar() {
    observador = new MutationObserver(correr);
    observador.observe(document.body, { childList: true, subtree: true });
    correr();
  }

  if (document.readyState === 'loading') {
    document.addEventListener('DOMContentLoaded', arrancar);
  } else {
    arrancar();
  }
})();
