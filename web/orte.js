// Beschriftungen, Infokarten, Wander-/Radrouten und Suche (Daten: OpenStreetMap)
import * as THREE from 'three';

const el = (art, klasse, text) => { const e = document.createElement(art); if (klasse) e.className = klasse; if (text != null) e.textContent = text; return e; };
const SVG = {
  kultur: 'M8 1v3M6.5 2.5h3M8 4 4 8v7h8V8zM7 15v-3h2v3', freizeit: 'M3 15 8 2l5 13M5 10h6M8 10v3',
  essen: 'M4 1v5a2 2 0 0 0 4 0V1M6 1v14M12 15V1c-2 1-3 3-3 7h3', service: 'M8 7v5M8 4v.5M8 1a7 7 0 1 0 .01 0z',
  halt: 'M3 2h10v10H3zM3 8h10M5 12v2M11 12v2', wege: 'M8 15V1M8 3h5l2 1.5L13 6H8M8 7H3L1 8.5 3 10h5', betrieb: 'M2 15V6l4 3V6l4 3V3h4v12z',
};
const REICHWEITE = [160, 260, 480, 950, 1900, 6500];
const norm = s => s.toLowerCase().normalize('NFD').replace(/[\u0300-\u036f]/g, '').replace(/ß/g, 'ss').replace(/str\.?(?=\s|$)/g, 'strasse');

export function machOrte(D, { hoehe, kamera, handy, flieg, neu, holeAdressen }) {
  const ebene = document.getElementById('schilder'), karte = document.getElementById('info');
  const aktiv = new Set(), gruppe = new THREE.Group(), uBreite = { value: 2 };
  const eintraege = [];
  for (const o of D.orte) eintraege.push({ ...o, z: hoehe(o.x, o.y) + ({ ort: 26, kultur: 13, essen: 10, service: 9, betrieb: 9 }[o.k] ?? 3.5) });
  for (const [n, x, y] of D.strassen) eintraege.push({ n, a: 'Straße', k: 'strassen', p: 1.2, x, y, z: hoehe(x, y) + 1.5, i: [], u: '' });
  D.routen.forEach(r => {
    const l = r.l.reduce((a, b) => a.length > b.length ? a : b), [x, y] = l[l.length >> 1];
    r.mitte = [x, y];
    if (r.n) eintraege.push({ ...r, k: 'wege', p: 3, x, y, z: hoehe(x, y) + 3, route: r });
  });

  // --- Infokarte ---
  let gewaehlt = null;
  function zeige(o) {
    gewaehlt = o;
    karte.hidden = !o;
    if (o) {
      const zu = el('button', 'zu', '×'); zu.type = 'button'; zu.setAttribute('aria-label', 'Schließen'); zu.onclick = () => zeige(null);
      const teile = [zu, el('strong', '', o.n || o.a)];
      if (o.n) teile.push(el('div', 'art', o.a));
      if (o.i?.length) {
        const dl = el('dl');
        for (const [b, w] of o.i) {
          const dd = el('dd');
          if (b === 'Telefon') { const a = el('a', '', w); a.href = 'tel:' + w.replace(/[^+\d]/g, ''); dd.append(a); } else dd.textContent = w;
          dl.append(el('dt', '', b), dd);
        }
        teile.push(dl);
      }
      if (/^https?:\/\//.test(o.u || '')) { const a = el('a', '', o.u.includes('wikipedia.org') ? 'Wikipedia' : 'Website'); a.href = o.u; a.target = '_blank'; a.rel = 'noopener'; teile.push(a); }
      karte.replaceChildren(...teile);
    }
    neu();
  }

  // --- Schilder: wichtigste zuerst, ohne Überdeckung, nicht hinter Bergen ---
  const vorrat = [], v = new THREE.Vector3(), hoechstens = handy ? 20 : 42;
  const verdeckt = (o, d) => {
    const c = kamera.position, n = Math.min(24, Math.ceil(d / 25));
    for (let i = 1; i < n; i++) { const t = i / n; if (hoehe(c.x + (o.x - c.x) * t, -(c.z + (-o.y - c.z) * t)) > c.y + (o.z - c.y) * t) return true; }
    return false;
  };
  const breiten = new Map(), mess = document.createElement('canvas').getContext('2d');
  const breite = o => {
    const k = o.k + (o.n || o.a);
    if (!breiten.has(k)) { mess.font = `${o.k === 'ort' ? '700 15px' : '500 12.5px'} system-ui, sans-serif`; breiten.set(k, Math.min(190, mess.measureText(o.n || o.a).width) + (SVG[o.k] ? 30 : 12)); }
    return breiten.get(k);
  };
  const zeichne = (bb, hh) => {
    const c = kamera.position, liste = [];
    for (const o of eintraege) {
      if (!aktiv.has(o.k) && o !== gewaehlt) continue;
      const d = Math.hypot(o.x - c.x, o.z - c.y, -o.y - c.z);
      if (o !== gewaehlt && d > REICHWEITE[Math.max(0, Math.round(o.p))] * (handy ? .8 : 1)) continue;
      v.set(o.x, o.z, -o.y).project(kamera);
      if (v.z > 1 || Math.abs(v.x) > 1.05 || Math.abs(v.y) > 1.05) continue;
      liste.push([o === gewaehlt ? 1e9 : o.p * 2.2 - Math.log2(d + 30), o, (v.x + 1) / 2 * bb, (1 - v.y) / 2 * hh, d]);
    }
    liste.sort((a, b) => b[0] - a[0]);
    const belegt = [];
    let n = 0;
    for (const [, o, x, y, d] of liste) {
      if (n >= hoechstens) break;
      const w = breite(o) / 2 + 3, r = [x - w, y - 32, x + w, y];
      if (r[1] < 62 || y > hh - 34 || belegt.some(q => r[0] < q[2] && r[2] > q[0] && r[1] < q[3] && r[3] > q[1])) continue;
      if (o !== gewaehlt && verdeckt(o, d)) continue;
      belegt.push(r);
      let e = vorrat[n];
      if (!e) {
        e = vorrat[n] = el('button'); e.type = 'button';
        e.onclick = () => zeige(e.ort);
        ebene.append(e);
      }
      if (e.ort !== o) {
        e.ort = o;
        e.replaceChildren();
        if (SVG[o.k]) {
          const s = document.createElementNS('http://www.w3.org/2000/svg', 'svg'), p = document.createElementNS('http://www.w3.org/2000/svg', 'path');
          s.setAttribute('viewBox', '0 0 16 16'); s.setAttribute('aria-hidden', 'true'); p.setAttribute('d', SVG[o.k]); s.append(p); e.append(s);
        }
        e.append(el('span', '', o.n || o.a));
        e.style.setProperty('--rf', o.f || '');
      }
      e.className = `schild k-${o.k}${o === gewaehlt ? ' an' : ''}`;
      e.style.transform = `translate(${x.toFixed(1)}px,${y.toFixed(1)}px) translate(-50%,-100%)`;
      e.hidden = false;
      n++;
    }
    for (; n < vorrat.length; n++) vorrat[n].hidden = true;
    uBreite.value = THREE.MathUtils.clamp(c.y - hoehe(c.x, -c.z), 60, 1600) * .0042 + .5;
  };

  // --- Routen als Bänder auf dem Gelände; im Wald schwach durchscheinend ---
  for (const r of D.routen) {
    const p = [], q = [], idx = [];
    for (const l of r.l) {
      const pkt = [];
      for (let i = 0; i + 1 < l.length; i++) {
        const [x1, y1] = l[i], [x2, y2] = l[i + 1], n = Math.max(1, Math.ceil(Math.hypot(x2 - x1, y2 - y1) / 4));
        for (let k = 0; k < n; k++) pkt.push([x1 + (x2 - x1) * k / n, y1 + (y2 - y1) * k / n]);
      }
      pkt.push(l.at(-1));
      pkt.forEach(([x, y], i) => {
        const a = pkt[Math.max(0, i - 1)], b = pkt[Math.min(pkt.length - 1, i + 1)], L = Math.hypot(b[0] - a[0], b[1] - a[1]) || 1;
        const nx = (b[1] - a[1]) / L, nz = (b[0] - a[0]) / L, s = p.length / 3, h = Math.max(hoehe(x, y), hoehe(x + nx, y - nz), hoehe(x - nx, y + nz));
        for (const e of [-1, 1]) { p.push(x, h + .35, -y); q.push(nx * e, nz * e); }
        if (i) idx.push(s - 2, s, s - 1, s - 1, s, s + 1);
      });
    }
    const g = new THREE.BufferGeometry();
    g.setAttribute('position', new THREE.Float32BufferAttribute(p, 3));
    g.setAttribute('quer', new THREE.Float32BufferAttribute(q, 2));
    g.setIndex(idx);
    for (const durch of [false, true]) {
      const m = new THREE.MeshBasicMaterial({ color: r.f, transparent: true, opacity: durch ? .3 : .95, depthTest: !durch, depthWrite: false, side: THREE.DoubleSide, polygonOffset: true, polygonOffsetFactor: -4, polygonOffsetUnits: -8 });
      m.onBeforeCompile = s => {
        s.uniforms.uBreite = uBreite;
        s.vertexShader = s.vertexShader.replace('#include <common>', '#include <common>\nattribute vec2 quer; uniform float uBreite;')
          .replace('#include <begin_vertex>', '#include <begin_vertex>\ntransformed.xz += quer * uBreite; transformed.y += uBreite * .22;');
      };
      const netz = new THREE.Mesh(g, m);
      netz.renderOrder = durch ? 3 : 4;
      netz.frustumCulled = false;
      gruppe.add(netz);
    }
  }
  const routeBei = (x, y) => {
    let best = [Math.max(7, uBreite.value * 2.5), null];
    if (gruppe.visible) for (const r of D.routen) for (const l of r.l) for (let i = 0; i + 1 < l.length; i++) {
      const [a, b] = l[i], [c, d] = l[i + 1], t = THREE.MathUtils.clamp(((x - a) * (c - a) + (y - b) * (d - b)) / ((c - a) ** 2 + (d - b) ** 2 || 1), 0, 1);
      const q = Math.hypot(a + (c - a) * t - x, b + (d - b) * t - y);
      if (q < best[0]) best = [q, r];
    }
    return best[1];
  };

  // --- Suche ---
  const feld = document.getElementById('suchfeld'), treffer = document.getElementById('treffer');
  let index = null;
  const baueIndex = async () => {
    if (index) return;
    index = [];
    const gesehen = new Set();
    for (const o of eintraege) {
      if (o.k === 'strassen') { if (gesehen.has(o.n)) continue; gesehen.add(o.n); }
      index.push({ t: o.n || o.a, u: o.n ? o.a : '', s: norm(`${o.n} ${o.a}`), w: o.p, o });
    }
    const adr = await holeAdressen().catch(() => []);
    for (const [t, ortname, x, y] of adr) index.push({ t, u: ortname, s: norm(`${t} ${ortname}`), w: ortname === 'Röthis' ? .5 : 0, o: { n: t, a: 'Adresse', k: 'adresse', p: 5, x, y, z: hoehe(x, y) + 9, i: ortname ? [['Ort', ortname]] : [], u: '' } });
    if (feld.value) suche();
  };
  let letzte = [];
  const waehle = q => {
    treffer.hidden = true; feld.blur(); feld.setAttribute('aria-expanded', 'false');
    zeige(q.o);
    flieg(q.o.x, q.o.y, q.o.k === 'ort' ? 700 : q.o.route ? 500 : 130);
  };
  function suche() {
    const w = norm(feld.value.trim()).split(/\s+/).filter(Boolean);
    letzte = !w.length || !index ? [] : index.filter(e => w.every(q => e.s.includes(q)))
      .map(e => [(e.s.startsWith(w.join(' ')) ? 6 : 0) + (w.every(q => (' ' + e.s).includes(' ' + q)) ? 4 : 0) + e.w - e.s.length * .02, e])
      .sort((a, b) => b[0] - a[0]).slice(0, handy ? 6 : 9).map(e => e[1]);
    treffer.replaceChildren(...letzte.map(e => {
      const b = el('button'); b.type = 'button'; b.append(el('span', '', e.t), el('small', '', e.u)); b.onclick = () => waehle(e); return b;
    }));
    if (w.length && index && !letzte.length) treffer.append(el('p', '', 'Nichts gefunden'));
    treffer.hidden = !w.length || !index;
    feld.setAttribute('aria-expanded', String(!treffer.hidden));
  }
  feld.addEventListener('focus', () => { baueIndex(); suche(); });
  feld.addEventListener('input', suche);
  document.getElementById('suche').addEventListener('submit', e => { e.preventDefault(); if (letzte[0]) waehle(letzte[0]); });
  document.getElementById('suche').addEventListener('keydown', e => {
    if (e.key === 'Escape') { treffer.hidden = true; feld.focus(); }
    const k = [...treffer.querySelectorAll('button')], i = k.indexOf(document.activeElement);
    if (e.key === 'ArrowDown' && k.length) { e.preventDefault(); k[Math.min(i + 1, k.length - 1)].focus(); }
    if (e.key === 'ArrowUp' && i >= 0) { e.preventDefault(); (k[i - 1] ?? feld).focus(); }
  });

  const schalte = (k, an) => { an ? aktiv.add(k) : aktiv.delete(k); if (k === 'wege') gruppe.visible = an; neu(); };
  return { gruppe, zeichne, zeige, routeBei, schalte, get offen() { return gewaehlt; } };
}
