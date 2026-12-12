/* Editor smlouvy: záložky, zapínání pasáží s živým náhledem a číslováním, živé doplňování údajů do textu. */
(function () {
  const form = document.getElementById('smlouva-form');
  if (!form) return;
  const RIM = ['I', 'II', 'III', 'IV', 'V', 'VI', 'VII', 'VIII', 'IX', 'X', 'XI', 'XII', 'XIII', 'XIV', 'XV', 'XVI', 'XVII'];
  // záložky
  const taby = form.querySelectorAll('.karta-taby [data-panel]');
  function ukaz(id) {
    taby.forEach(b => { const a = b.dataset.panel === id; b.classList.toggle('aktivni', a); b.setAttribute('aria-selected', a);
      document.getElementById(b.dataset.panel).hidden = !a; });
    // karta s podpisem patří k záložce „Odeslání a podpis“, tlačítko Uložit k ostatním
    const podpis = document.getElementById('podpis'); if (podpis) podpis.hidden = id !== 't-stav';
    const ulozit = form.querySelector('.tlacitka-formulare'); if (ulozit) ulozit.hidden = id === 't-stav';
    try { sessionStorage.setItem('wfk-smlouva-tab', id); } catch (e) {}
  }
  taby.forEach(b => b.addEventListener('click', () => ukaz(b.dataset.panel)));
  let t = null; try { t = sessionStorage.getItem('wfk-smlouva-tab'); } catch (e) {}
  ukaz(t && document.getElementById(t) ? t : 't-pasaze');

  const nahled = document.getElementById('sml-nahled');
  function esc(s) { return String(s).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;'); }
  function udaje() {
    const d = Object.assign({}, window.SML_UDAJE || {});
    form.querySelectorAll('[data-udaj]').forEach(e => { d[e.dataset.udaj] = e.value; });
    return d;
  }
  function vypln(text, d) {
    return text.replace(/\{([a-zA-Z0-9_]+)\}/g, (m, k) => (d[k] && String(d[k]).trim()) ? d[k] : '…………………');
  }
  function html(text) {
    let out = '', ul = [];
    text.split('\n').forEach(r => {
      if (r.startsWith('- ')) { ul.push('<li>' + esc(r.slice(2)) + '</li>'); return; }
      if (ul.length) { out += '<ul>' + ul.join('') + '</ul>'; ul = []; }
      if (r.trim()) out += "<span class='r'>" + esc(r) + '</span>';
    });
    if (ul.length) out += '<ul>' + ul.join('') + '</ul>';
    return out;
  }
  function prekresli(kod) {
    const d = udaje();
    form.querySelectorAll('textarea[data-text]' + (kod ? '[data-text="' + kod + '"]' : '')).forEach(ta => {
      const el = nahled.querySelector('.sml-pasaz[data-kod="' + ta.dataset.text + '"] .p-text');
      if (el) el.innerHTML = html(vypln(ta.value, d));
    });
  }
  function cisluj() {
    let c = 0;
    nahled.querySelectorAll('.sml-clanek').forEach(sec => {
      const pas = [...sec.querySelectorAll('.sml-pasaz')].filter(p => !p.classList.contains('vypnuto'));
      sec.hidden = pas.length === 0;
      if (sec.dataset.clanek === 'strany' || !pas.length) return;
      c += 1;
      const h = sec.querySelector('.c-cislo'); if (h) h.textContent = 'Článek ' + (RIM[c - 1] || c) + '. ';
      pas.forEach((p, i) => { const n = p.querySelector('.p-cislo'); if (n) n.textContent = c + '.' + (i + 1) + '.'; });
    });
  }
  form.querySelectorAll('[data-prepinac]').forEach(cb => cb.addEventListener('change', () => {
    const p = nahled.querySelector('.sml-pasaz[data-kod="' + cb.dataset.prepinac + '"]');
    if (p) p.classList.toggle('vypnuto', !cb.checked);
    cb.closest('.sml-volba').classList.toggle('vyp', !cb.checked);
    cisluj();
    if (cb.checked && p) p.scrollIntoView({block: 'nearest', behavior: 'smooth'});
  }));
  form.querySelectorAll('textarea[data-text]').forEach(ta => ta.addEventListener('input', () => prekresli(ta.dataset.text)));
  form.querySelectorAll('[data-udaj]').forEach(e => e.addEventListener('input', () => prekresli()));
  // klik na pasáž v náhledu → najde ji v seznamu
  nahled.addEventListener('click', e => {
    const p = e.target.closest('.sml-pasaz'); if (!p) return;
    const v = form.querySelector('.sml-volba[data-kod="' + p.dataset.kod + '"]');
    if (v) { v.scrollIntoView({block: 'center', behavior: 'smooth'}); v.classList.add('blik'); setTimeout(() => v.classList.remove('blik'), 1200); }
  });
  cisluj();
})();
