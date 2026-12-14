// Modul Nahrát: soubory po kusech (8 MB) přes aplikaci na Google Disk do složky obchodního případu.
(function () {
  const f = document.getElementById('nahrat-formular');
  if (!f) return;
  const zona = document.getElementById('nahrat-zona');
  const vstup = document.getElementById('nahrat-soubory');
  const seznam = document.getElementById('nahrat-seznam');
  const pripad = document.getElementById('nahrat-pripad');
  const slozka = document.getElementById('nahrat-slozka');

  function filtrujSlozky() {                       // jen složky, kam smí uživatel u vybrané zakázky nahrávat
    const o = pripad.selectedOptions[0];
    const povolene = o && o.dataset.slozky ? o.dataset.slozky.split(',') : [];
    for (const x of slozka.options) if (x.value !== 'auto') x.hidden = povolene.indexOf(x.value) < 0;
    if (slozka.selectedOptions[0] && slozka.selectedOptions[0].hidden) slozka.value = 'auto';
  }
  const cil = document.getElementById('nahrat-cil');
  const cilPole = document.getElementById('nahrat-cil-pole');
  const nova = document.getElementById('nahrat-nova');
  const novaPole = document.getElementById('nahrat-nova-pole');
  let vychoziCil = cil ? cil.dataset.vychozi : '';

  async function nactiSlozky() {                   // vlastní složky pod vybranou podsložkou
    if (!cil) return;
    const vlastni = pripad.value && slozka.value !== 'auto';
    cilPole.hidden = novaPole.hidden = !vlastni;
    if (!vlastni) { cil.value = ''; nova.value = ''; return; }
    cil.length = 1;
    try {
      const r = await (await fetch('/data/' + encodeURIComponent(pripad.value) + '/slozky?klic=' + encodeURIComponent(slozka.value))).json();
      for (const s of (r.slozky || [])) { const o = new Option(s.cesta, s.id); cil.add(o); }
      if (vychoziCil) { cil.value = vychoziCil; vychoziCil = ''; }
    } catch (e) { /* bez seznamu – nahraje se přímo do podsložky */ }
  }
  pripad.addEventListener('change', () => { filtrujSlozky(); nactiSlozky(); });
  slozka.addEventListener('change', nactiSlozky);
  filtrujSlozky();
  nactiSlozky();

  async function nahraj(soubor) {
    const li = document.createElement('li');
    li.innerHTML = '<strong></strong> <span class="napoveda"></span><div class="nahrat-pruh"><span></span></div>';
    li.querySelector('strong').textContent = soubor.name;
    const stav = li.querySelector('.napoveda'), pruh = li.querySelector('.nahrat-pruh span');
    seznam.prepend(li);
    if (!pripad.value) { stav.textContent = 'vyberte zakázku'; return; }
    const d = new FormData(f);
    d.set('nazev', soubor.name); d.set('velikost', soubor.size); d.set('mime', soubor.type || '');
    try {
      const r = await (await fetch('/nahrat/start', {method: 'POST', body: d})).json();
      if (!r.ok) { stav.textContent = r.zprava; li.classList.add('chyba'); return; }
      stav.textContent = '→ ' + r.slozka;
      if (nova && nova.value.trim() && r.cil) {     // nová složka je založená – další soubory a výběr už do ní
        let o = [...cil.options].find(x => x.value === r.cil);
        if (!o) { o = new Option(r.slozka.split(' / ').slice(1).join(' / '), r.cil); cil.add(o); }
        cil.value = r.cil; nova.value = '';
      }
      let od = 0;
      while (od < soubor.size) {
        const kus = soubor.slice(od, Math.min(od + r.kus, soubor.size));
        const x = await (await fetch('/nahrat/' + r.id + '/kus?od=' + od,
          {method: 'POST', headers: {'Content-Type': 'application/octet-stream'}, body: kus})).json();
        if (!x.ok) { stav.textContent = x.zprava; li.classList.add('chyba'); return; }
        od = x.prijato;
        pruh.style.width = Math.round(od / soubor.size * 100) + '%';
        if (x.hotovo) { stav.textContent = '→ ' + r.slozka + ' · uloženo'; li.classList.add('hotovo'); break; }
      }
    } catch (e) {
      stav.textContent = 'spojení se přerušilo – zkuste soubor nahrát znovu'; li.classList.add('chyba');
    }
  }
  async function vsechny(soubory) { for (const s of soubory) await nahraj(s); }
  vstup.addEventListener('change', () => { vsechny([...vstup.files]); vstup.value = ''; });
  zona.addEventListener('dragover', e => { e.preventDefault(); zona.classList.add('nad'); });
  zona.addEventListener('dragleave', () => zona.classList.remove('nad'));
  zona.addEventListener('drop', e => { e.preventDefault(); zona.classList.remove('nad'); vsechny([...e.dataTransfer.files]); });
})();
