// Obecný výběr záznamu: okno se seznamem, hledáním (filtr při psaní), klávesnicí a rychlým založením (+).
(function () {
  let dlg, pole, polozky = [], index = -1, meta = null, casovac = null, dotaz = 0;
  const el = (tag, cls, text) => { const e = document.createElement(tag); if (cls) e.className = cls; if (text != null) e.textContent = text; return e; };

  function postav() {
    if (dlg) return;
    dlg = el('dialog', 'vyber-okno');
    dlg.setAttribute('aria-labelledby', 'vyber-titulek');
    dlg.innerHTML = '<div class="vyber-hlava"><h2 id="vyber-titulek"></h2><button type="button" class="vyber-zavrit" aria-label="Zavřít">×</button></div>' +
      '<div class="vyber-seznam-cast"><div class="vyber-hledani"><input type="search" class="vyber-q" placeholder="Hledat – část názvu, IČO, kód…" aria-label="Hledat" autocomplete="off">' +
      '<button type="button" class="vyber-novy btn maly" hidden>+ <span></span></button></div>' +
      '<ul class="vyber-seznam" role="listbox"></ul><div class="vyber-prazdne napoveda" hidden></div></div>' +
      '<form class="vyber-formular" hidden><div class="vyber-pole mrizka"></div><p class="vyber-chyba cervene"></p>' +
      '<p><button class="btn ulozit" type="submit">Založit a vybrat</button> <button type="button" class="btn sedy vyber-zpet">Zpět na seznam</button></p></form>';
    document.body.append(dlg);
    dlg.querySelector('.vyber-zavrit').onclick = () => dlg.close();
    dlg.addEventListener('click', e => { if (e.target === dlg) dlg.close(); });       // klik mimo okno
    const q = dlg.querySelector('.vyber-q');
    q.addEventListener('input', () => { clearTimeout(casovac); casovac = setTimeout(() => nacti(q.value), 180); });
    q.addEventListener('keydown', e => {
      if (e.key === 'ArrowDown') { e.preventDefault(); zvyrazni(index + 1); }
      else if (e.key === 'ArrowUp') { e.preventDefault(); zvyrazni(index - 1); }
      else if (e.key === 'Enter') { e.preventDefault(); if (polozky[index]) vyber(polozky[index]); }
    });
    dlg.querySelector('.vyber-novy').onclick = () => formular(true);
    dlg.querySelector('.vyber-zpet').onclick = () => formular(false);
    dlg.querySelector('.vyber-formular').addEventListener('submit', zaloz);
  }

  async function nacti(q) {
    const moje = ++dotaz;
    try {
      const r = await fetch('/api/vyber/' + pole.dataset.druh + '?q=' + encodeURIComponent(q || ''));
      const d = await r.json();
      if (moje !== dotaz) return;
      if (!r.ok) { ukaz([], d.detail || 'Seznam se nepodařilo načíst.'); return; }
      meta = d;
      dlg.querySelector('#vyber-titulek').textContent = d.titulek;
      const novy = dlg.querySelector('.vyber-novy');
      novy.hidden = !d.novy; if (d.novy) novy.querySelector('span').textContent = d.novy;
      ukaz(d.polozky, q ? 'Nic nenalezeno.' + (d.novy ? ' Můžete založit nový záznam tlačítkem +.' : '') : 'Seznam je prázdný.');
    } catch (e) { ukaz([], 'Spojení selhalo, zkuste to znovu.'); }
  }

  function ukaz(seznam, prazdne) {
    polozky = seznam; index = -1;
    const ul = dlg.querySelector('.vyber-seznam'); ul.replaceChildren();
    const vybrane = pole.querySelector('.vyber-id').value;
    seznam.forEach((p, i) => {
      const li = el('li', 'vyber-polozka'); li.setAttribute('role', 'option'); li.dataset.i = i;
      li.append(el('div', 'vyber-nazev', p.nazev)); if (p.popis) li.append(el('div', 'vyber-popis', p.popis));
      if (String(p.id) === vybrane) li.classList.add('vybrana');
      li.onclick = () => vyber(p); li.onmousemove = () => zvyrazni(i, true);
      ul.append(li);
    });
    const pr = dlg.querySelector('.vyber-prazdne'); pr.hidden = seznam.length > 0; pr.textContent = prazdne;
    if (seznam.length) zvyrazni(Math.max(0, seznam.findIndex(p => String(p.id) === vybrane)));
  }

  function zvyrazni(i, mys) {
    const li = dlg.querySelectorAll('.vyber-polozka'); if (!li.length) return;
    index = Math.max(0, Math.min(li.length - 1, i));
    li.forEach((x, j) => { x.classList.toggle('aktivni', j === index); x.setAttribute('aria-selected', j === index); });
    if (!mys) li[index].scrollIntoView({block: 'nearest'});
  }

  function vyber(p) {
    pole.querySelector('.vyber-id').value = p.id;
    pole.querySelector('.vyber-text').value = p.nazev;
    pole.querySelector('.vyber-text').setCustomValidity('');
    const x = pole.querySelector('.vyber-smazat'); if (x) x.hidden = false;
    dlg.close();
    pole.dispatchEvent(new CustomEvent('wf-vyber', {detail: p, bubbles: true}));
    pole.querySelector('.vyber-text').focus();
  }

  function formular(ano) {
    dlg.querySelector('.vyber-seznam-cast').hidden = ano;
    const f = dlg.querySelector('.vyber-formular'); f.hidden = !ano;
    if (!ano) { dlg.querySelector('.vyber-q').focus(); return; }
    dlg.querySelector('#vyber-titulek').textContent = meta.novy;
    const box = f.querySelector('.vyber-pole'); box.replaceChildren(); f.querySelector('.vyber-chyba').textContent = '';
    meta.pole.forEach((p, i) => {
      const d = el('div'); const l = el('label', null, p.popis); const inp = el('input');
      inp.name = p.jmeno; inp.type = p.typ === 'email' ? 'email' : 'text'; if (p.typ === 'cislo') inp.inputMode = 'decimal';
      if (p.povinne) inp.required = true;
      if (i === 0) inp.value = dlg.querySelector('.vyber-q').value.trim();
      d.append(l, inp); box.append(d);
    });
    box.querySelector('input').focus();
  }

  async function zaloz(e) {
    e.preventDefault();
    const f = e.target, data = Object.fromEntries(new FormData(f).entries());
    const chyba = f.querySelector('.vyber-chyba'); chyba.textContent = '';
    try {
      const r = await fetch('/api/vyber/' + pole.dataset.druh, {method: 'POST', headers: {'Content-Type': 'application/json'}, body: JSON.stringify(data)});
      const d = await r.json();
      if (!r.ok) { chyba.textContent = d.detail || 'Nepodařilo se založit.'; return; }
      formular(false); vyber(d);
    } catch (err) { chyba.textContent = 'Spojení selhalo, zkuste to znovu.'; }
  }

  window.wfVyberOtevri = function (prvek) {
    postav(); pole = prvek.closest('.vyber-zaznam');
    formular(false);
    const q = dlg.querySelector('.vyber-q'); q.value = '';
    dlg.querySelector('.vyber-seznam').replaceChildren(); dlg.querySelector('.vyber-prazdne').hidden = true;
    dlg.showModal(); q.focus(); nacti('');
  };
  window.wfVyberSmaz = function (b) {
    const p = b.closest('.vyber-zaznam');
    p.querySelector('.vyber-id').value = ''; p.querySelector('.vyber-text').value = ''; b.hidden = true;
    p.dispatchEvent(new CustomEvent('wf-vyber', {detail: null, bubbles: true}));
  };
  // povinný výběr: readonly pole prohlížeč nekontroluje – zkontrolovat při odeslání formuláře
  document.addEventListener('submit', e => {
    const chybi = [...e.target.querySelectorAll('.vyber-zaznam[data-povinne]')].find(p => !p.querySelector('.vyber-id').value);
    if (chybi) {
      e.preventDefault();
      const t = chybi.querySelector('.vyber-text');
      t.setCustomValidity('Vyberte ze seznamu.'); t.reportValidity();
      setTimeout(() => t.setCustomValidity(''), 2500);
    }
  }, true);
})();
