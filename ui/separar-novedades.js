/* separarNovedades(texto) -> string[]
 * Parte un texto con varias fallas («Cable roto , vidrio trasero , aire no sirve») en ítems sueltos.
 * Separa por renglón, «;», « / », viñetas o numeración y comas; no corta comas entre números («1,5 litros», «15W,40»).
 * Si queda un solo fragmento devuelve el texto original. Espejo en Python: mantenimiento.separar_novedades
 * (los mismos casos se prueban en tests/fixtures/separar_novedades.json). Nunca separa sola: solo propone.
 */
(function (global) {
  'use strict';
  const MINIMO = 4;
  const VINETA = /^\s*(?:\d{1,2}\s*\)|\d{1,2}[.-](?=\s|$)|[-–—•*·>]+)\s*/;
  const CONECTOR = /^(?:y|e)\s+/i;

  function separarNovedades(texto) {
    const original = String(texto == null ? '' : texto).trim();
    if (!original) return [];
    const fragmentos = [];
    for (const renglon of original.split(/\r?\n|;|\s\/\s/)) {
      // numeración en el mismo renglón: «1) cable roto 2) vidrio»
      for (const tramo of renglon.split(/\s+(?=\d{1,2}\)\s)/)) {
        for (const parte of tramo.replace(VINETA, '').split(/,(?!\d)/)) fragmentos.push(parte);
      }
    }
    const items = [];
    for (const crudo of fragmentos) {
      let t = crudo.replace(VINETA, '').trim().replace(CONECTOR, '').replace(/[\s.,;:]+$/, '').trim();
      if (t.length < MINIMO) continue;
      items.push(t.charAt(0).toUpperCase() + t.slice(1));
    }
    return items.length > 1 ? items : [original];
  }

  global.separarNovedades = separarNovedades;
  if (typeof module !== 'undefined' && module.exports) module.exports = separarNovedades;
})(typeof window !== 'undefined' ? window : globalThis);
