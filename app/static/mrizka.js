/* Mřížka – řazení, filtry a volba sloupců pro všechny seznamy (table.seznam).
   Řádek záhlaví = první řádek tabulky se samými <th>. Tabulka s colspan/rowspan v datech (sekce, matice) se nemění.
   Volitelné:  <table data-mrizka="ne">       vypnout úplně
               <th data-skryty>               sloupec je ve výchozím stavu skrytý (uživatel ho může zapnout)
               <th data-razeni="ne">          sloupec nejde řadit / filtrovat (např. akce)
               <td data-hodnota="…">          hodnota pro řazení a filtr místo textu buňky
   Šířku sloupce jde změnit tažením za pravý okraj záhlaví (dvojklik = původní).
   Skryté sloupce, šířky a řazení si pamatuje prohlížeč (localStorage) pro danou stránku a tabulku. */
(function () {
  const KOLATOR = new Intl.Collator('cs', {numeric: true, sensitivity: 'base'});
  const MAX_VOLEB = 15;

  function ulozene(klic) { try { return JSON.parse(localStorage.getItem(klic) || '{}'); } catch (e) { return {}; } }
  function uloz(klic, data) { try { localStorage.setItem(klic, JSON.stringify(data)); } catch (e) { /* nic */ } }

  function text(td) {
    if (!td) return '';
    if (td.dataset.hodnota !== undefined) return td.dataset.hodnota.trim();
    const pole = td.querySelector('select');
    if (pole && pole.selectedOptions[0]) return pole.selectedOptions[0].textContent.trim();
    const vstup = td.querySelector('input:not([type=hidden]):not([type=checkbox])');
    if (vstup && !td.textContent.trim()) return vstup.value.trim();
    return td.textContent.replace(/\s+/g, ' ').trim();
  }

  // „1 234,50 Kč“, „12 %“, „-3,5“ → číslo; „11. 12. 2026 16:52“ / „11.12.2026“ → čas; jinak null
  function hodnota(s) {
    const iso = s.match(/^(\d{4})-(\d{2})-(\d{2})(?:[ T](\d{2}):(\d{2}))?/);
    if (iso) return new Date(+iso[1], iso[2] - 1, +iso[3], +(iso[4] || 0), +(iso[5] || 0)).getTime();
    const d = s.match(/^(\d{1,2})\.\s?(\d{1,2})\.\s?(\d{4})(?:\s+(\d{1,2}):(\d{2}))?/);
    if (d) return new Date(+d[3], d[2] - 1, +d[1], +(d[4] || 0), +(d[5] || 0)).getTime();
    const c = s.replace(/[\s ]/g, '').replace(/(Kč|EUR|€|%|ks|m²|m³|m|h|dní|dny|den)$/i, '');
    if (/^[-+]?\d+(,\d+)?$/.test(c)) return parseFloat(c.replace(',', '.'));
    return null;
  }

  function porovnej(a, b) {
    const x = hodnota(a), y = hodnota(b);
    if (x !== null && y !== null) return x - y;
    if (a === '' && b !== '') return 1;          // prázdné vždy na konec
    if (b === '' && a !== '') return -1;
    return KOLATOR.compare(a, b);
  }

  function pripravit(tab, poradi) {
    if (tab.dataset.mrizka === 'ne' || tab.classList.contains('matice') || tab.dataset.mrizkaHotovo) return;
    const radky = Array.from(tab.rows);
    const iz = radky.findIndex(r => r.cells.length && Array.from(r.cells).every(c => c.tagName === 'TH'));
    if (iz < 0) return;
    const zahlavi = radky[iz];
    const hlavy = Array.from(zahlavi.cells);
    if (hlavy.some(h => h.colSpan > 1 || h.rowSpan > 1)) return;
    let n = hlavy.length;
    const data = radky.slice(iz + 1);
    const prazdne = data.filter(r => r.cells.length === 1 && r.cells[0].colSpan > 1);
    const telo = data.filter(r => !prazdne.includes(r));
    if (telo.some(r => r.cells.length !== n || Array.from(r.cells).some(c => c.colSpan > 1 || c.rowSpan > 1 || c.tagName === 'TH'))) return;
    if (n < 2) return;
    tab.dataset.mrizkaHotovo = '1';
    const druh = tab.dataset.hromadne || '';
    let akce = [];
    try { akce = JSON.parse(tab.dataset.akce || '[]'); } catch (e) { akce = []; }
    if (druh) {                                   // sloupec zaškrtávátek pro hromadný výběr
      const th = document.createElement('th');
      th.className = 'vyber';
      th.dataset.razeni = 'ne';
      th.innerHTML = '<input type="checkbox" data-vybrat-vse title="Označit vše zobrazené" aria-label="Označit vše zobrazené">';
      zahlavi.insertBefore(th, zahlavi.firstChild);
      telo.forEach(r => {
        const td = document.createElement('td');
        td.className = 'vyber';
        td.innerHTML = `<input type="checkbox" data-vyber value="${(r.dataset.id || '').replace(/"/g, '&quot;')}" aria-label="Označit řádek">`;
        r.insertBefore(td, r.firstChild);
      });
      prazdne.forEach(r => { r.cells[0].colSpan += 1; });
      hlavy.unshift(th);
      n += 1;
    }

    const klic = 'wf-mrizka:' + location.pathname + ':' + (tab.id || poradi) + (druh ? ':v' : '');
    const stav = Object.assign({skryte: null, razeni: null, strana: 50}, ulozene(klic));
    const vychoziSkryte = hlavy.map((h, i) => h.hasAttribute('data-skryty') ? i : -1).filter(i => i >= 0);
    let skryte = new Set(Array.isArray(stav.skryte) ? stav.skryte.filter(i => i < n) : vychoziSkryte);
    let razeni = stav.razeni && stav.razeni.sloupec < n ? stav.razeni : null;   // {sloupec, smer: 1 | -1}
    const filtry = new Array(n).fill('');
    const puvodni = telo.slice();
    const nazvy = hlavy.map(h => h.textContent.replace(/\s+/g, ' ').trim() || '(bez názvu)');
    const lzeRadit = hlavy.map(h => h.dataset.razeni !== 'ne' && h.textContent.trim() !== '');

    // --- lišta nad tabulkou
    const velka = telo.length >= 5 || vychoziSkryte.length > 0 || !!druh || tab.hasAttribute('data-mrizka-lista');
    const smiExport = document.body.dataset.export === '1';
    const lista = document.createElement('div');
    lista.className = 'mrizka-lista';
    const esc = t => String(t).replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/"/g, '&quot;');
    lista.innerHTML =
      '<button type="button" class="btn sedy maly" data-akce="filtry" aria-expanded="false">Filtry</button>' +
      '<span class="mrizka-sloupce"><button type="button" class="btn sedy maly" data-akce="sloupce" aria-expanded="false">Sloupce</button>' +
      '<div class="mrizka-menu" hidden></div></span>' +
      (smiExport ? '<span class="mrizka-sloupce mrizka-export"><button type="button" class="btn sedy maly" data-akce="export" aria-expanded="false">Export</button>' +
        '<div class="mrizka-menu" hidden><button type="button" class="odkaz" data-format="xlsx">Excel (.xlsx)</button>' +
        '<button type="button" class="odkaz" data-format="csv">CSV (středník, UTF-8)</button>' +
        '<p class="napoveda">Označené řádky, jinak všechny zobrazené; jen zobrazené sloupce.</p></div></span>' : '') +
      '<button type="button" class="odkaz" data-akce="vycistit" hidden>Zrušit filtry</button>' +
      '<span class="mrizka-vyber" hidden><strong class="mrizka-oznaceno"></strong>' +
      akce.map(a => `<button type="button" class="btn maly ${a.nebezpecne ? 'cerveny' : 'sedy'}" data-hromadna="${esc(a.kod)}">${esc(a.nazev)}</button>`).join('') +
      '<button type="button" class="odkaz napoveda" data-akce="vsechny" hidden></button>' +
      '<button type="button" class="odkaz napoveda" data-akce="odznacit">zrušit výběr</button></span>' +
      '<span class="mrizka-pocet napoveda" aria-live="polite"></span>';
    // lišta, tabulka a patička tvoří jeden celek uvnitř karty / panelu záložky (skrytá záložka skryje i lištu);
    // vodorovně se posouvá jen samotná tabulka
    let obal = tab.parentElement;
    if (!obal.classList.contains('mrizka-svitek')) {
      obal = document.createElement('div');
      obal.className = 'mrizka-svitek';
      tab.before(obal);
      obal.appendChild(tab);
    }
    const posun = () => obal.classList.toggle('posun', tab.offsetWidth > obal.clientWidth + 1);
    if (window.ResizeObserver) new ResizeObserver(posun).observe(obal);   // i když se skrytá záložka zobrazí
    else { requestAnimationFrame(posun); window.addEventListener('resize', posun); }
    const vnejsi = obal.parentElement.closest('.tabulka');
    if (vnejsi) vnejsi.classList.add('mrizka-obal');
    if (velka) {
      obal.before(lista);
      // tlačítka nad seznamem (+ Úkol, + Událost…) patří do stejné lišty – jeden řádek místo dvou
      const pred = lista.previousElementSibling;
      if (pred && pred.classList.contains('mrizka-pred')) {
        const skupina = document.createElement('span');
        skupina.className = 'mrizka-akce-pred';
        while (pred.firstChild) skupina.appendChild(pred.firstChild);
        lista.prepend(skupina);
        pred.remove();
      }
    }
    // spodní lišta: počet, součty sloupců <th data-soucet>, stránkování
    const VELIKOSTI = [50, 100, 150, 200, 0];
    let naStranku = [50, 100, 150, 200, 0].includes(stav.strana) ? stav.strana : 50;
    let stranka = 0;
    const souctove = hlavy.map((h, i) => h.hasAttribute('data-soucet') ? i : -1).filter(i => i >= 0);
    const pata = document.createElement('div');
    pata.className = 'mrizka-pata';
    pata.innerHTML = '<span class="mrizka-souhrn"></span><span class="mrizka-strankovani">' +
      '<label class="napoveda">Na stránku <select data-strana aria-label="Řádků na stránku">' +
      VELIKOSTI.map(v => `<option value="${v}" ${v === naStranku ? 'selected' : ''}>${v || 'vše'}</option>`).join('') +
      '</select></label><span class="mrizka-stranky"></span></span>';
    const sPata = velka || souctove.length || telo.length > 50;
    if (sPata) obal.after(pata);
    const exportMenu = lista.querySelector('.mrizka-export .mrizka-menu');
    const menu = lista.querySelector('.mrizka-sloupce:not(.mrizka-export) .mrizka-menu');
    menu.innerHTML = nazvy.map((t, i) => !hlavy[i].textContent.trim() ? '' :      // výběr řádků apod. – vždy vidět
      `<label class="zaskrt"><input type="checkbox" value="${i}" ${skryte.has(i) ? '' : 'checked'}> ${t.replace(/</g, '&lt;')}</label>`).join('') +
      '<button type="button" class="odkaz" data-akce="vychozi">Výchozí sloupce a šířky</button>' +
      '<p class="napoveda">Šířku sloupce změníte tažením za pravý okraj jeho záhlaví.</p>';

    // --- řádek filtrů (pod záhlavím)
    const rf = document.createElement('tr');
    rf.className = 'mrizka-filtry';
    rf.hidden = true;
    hlavy.forEach((h, i) => {
      const th = document.createElement('th');
      if (lzeRadit[i]) {
        const hodnoty = [...new Set(telo.map(r => text(r.cells[i])))].filter(Boolean).sort(porovnej);
        let pole;
        if (hodnoty.length > 1 && hodnoty.length <= MAX_VOLEB && hodnoty.length <= Math.max(3, telo.length * 0.6)
            && hodnoty.every(v => v.length <= 40)) {   // opakující se hodnoty = výběr, jinak hledání
          pole = document.createElement('select');
          pole.innerHTML = '<option value="">vše</option>' + hodnoty.map(v => `<option>${v.replace(/</g, '&lt;')}</option>`).join('');
        } else {
          pole = document.createElement('input');
          pole.type = 'search';
          pole.placeholder = 'hledat';
        }
        pole.setAttribute('aria-label', 'Filtr: ' + nazvy[i]);
        pole.dataset.sloupec = i;
        th.appendChild(pole);
      }
      rf.appendChild(th);
    });
    zahlavi.after(rf);

    // --- záhlaví: řazení
    hlavy.forEach((h, i) => {
      if (!lzeRadit[i]) return;
      h.classList.add('mrizka-raditelny');
      h.tabIndex = 0;
      h.title = 'Seřadit – klikněte znovu pro opačné pořadí';
      const prepni = () => {
        stranka = 0;
        if (!razeni || razeni.sloupec !== i) razeni = {sloupec: i, smer: 1};
        else if (razeni.smer === 1) razeni.smer = -1;
        else razeni = null;
        uloz(klic, {skryte: [...skryte], razeni, strana: naStranku});
        prekreslit();
      };
      h.addEventListener('click', e => { if (!e.target.closest('a,button,input,select,label')) prepni(); });
      h.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); prepni(); } });
    });

    // --- záhlaví: šířka sloupců (táhnout za pravý okraj, dvojklik = výchozí); pamatuje si prohlížeč
    const klicSirek = klic + ':sirky';
    const sirky = ulozene(klicSirek);
    const nastavSirku = (h, px) => { ['width', 'minWidth', 'maxWidth'].forEach(v => { h.style[v] = px ? px + 'px' : ''; }); };
    const pevne = () => tab.classList.toggle('mrizka-pevne', Object.keys(sirky).length > 0);
    hlavy.forEach((h, i) => {
      if (h.classList.contains('vyber')) return;
      h.classList.add('mrizka-sirka');
      const u = document.createElement('span');
      u.className = 'mrizka-uchyt';
      u.title = 'Táhnutím změníte šířku sloupce, dvojklikem vrátíte původní';
      h.appendChild(u);
      if (sirky[i]) nastavSirku(h, sirky[i]);
      u.addEventListener('pointerdown', e => {
        e.preventDefault();
        e.stopPropagation();
        const x0 = e.clientX, w0 = h.getBoundingClientRect().width;
        u.classList.add('tahne');
        try { u.setPointerCapture(e.pointerId); } catch (err) { /* nic */ }
        const pohyb = ev => { nastavSirku(h, Math.max(40, Math.round(w0 + ev.clientX - x0))); sirky[i] = parseInt(h.style.width, 10); pevne(); };
        const konec = () => {
          u.classList.remove('tahne');
          u.removeEventListener('pointermove', pohyb);
          u.removeEventListener('pointerup', konec);
          u.removeEventListener('pointercancel', konec);
          uloz(klicSirek, sirky);
        };
        u.addEventListener('pointermove', pohyb);
        u.addEventListener('pointerup', konec);
        u.addEventListener('pointercancel', konec);
      });
      u.addEventListener('click', e => e.stopPropagation());       // neřadit
      u.addEventListener('dblclick', e => { e.stopPropagation(); delete sirky[i]; nastavSirku(h, 0); pevne(); uloz(klicSirek, sirky); });
    });
    pevne();

    function prekreslit() {
      // sloupce
      Array.from(tab.rows).forEach(r => {
        if (prazdne.includes(r)) return;
        Array.from(r.cells).forEach((c, i) => c.classList.toggle('mrizka-skryty', skryte.has(i)));
      });
      // řazení
      hlavy.forEach((h, i) => {
        h.removeAttribute('aria-sort');
        h.classList.remove('vzestupne', 'sestupne');
        if (razeni && razeni.sloupec === i) {
          h.setAttribute('aria-sort', razeni.smer === 1 ? 'ascending' : 'descending');
          h.classList.add(razeni.smer === 1 ? 'vzestupne' : 'sestupne');
        }
      });
      const serazene = razeni
        ? puvodni.slice().sort((a, b) => razeni.smer * porovnej(text(a.cells[razeni.sloupec]), text(b.cells[razeni.sloupec])))
        : puvodni;
      const rodic = puvodni.length ? puvodni[0].parentNode : null;
      if (rodic) serazene.forEach(r => rodic.appendChild(r));
      prazdne.forEach(r => r.parentNode.appendChild(r));
      // filtry
      let videt = 0;
      const prosle = [];
      serazene.forEach(r => {
        const ok = filtry.every((f, i) => {
          if (!f) return true;
          const t = text(r.cells[i]);
          return f.presne ? t === f.hodnota : t.toLowerCase().includes(f.hodnota);
        });
        r.hidden = !ok;
        if (ok) { videt++; prosle.push(r); }
      });
      // stránkování (řádky mimo stránku jen skryté třídou – filtr, export a „označit vše“ s nimi dál počítají)
      const stran = naStranku ? Math.max(1, Math.ceil(prosle.length / naStranku)) : 1;
      if (stranka >= stran) stranka = stran - 1;
      prosle.forEach((r, i) => r.classList.toggle('mrizka-mimo', !!naStranku && (i < stranka * naStranku || i >= (stranka + 1) * naStranku)));
      if (sPata) {
        const od = prosle.length ? stranka * (naStranku || prosle.length) + 1 : 0;
        const doo = naStranku ? Math.min(prosle.length, (stranka + 1) * naStranku) : prosle.length;
        const st = pata.querySelector('.mrizka-stranky');
        st.innerHTML = stran > 1
          ? `<button type="button" class="btn sedy maly" data-stranka="${stranka - 1}" ${stranka === 0 ? 'disabled' : ''} aria-label="Předchozí stránka">‹</button>` +
            `<span>${od}–${doo} z ${prosle.length}</span>` +
            `<button type="button" class="btn sedy maly" data-stranka="${stranka + 1}" ${stranka >= stran - 1 ? 'disabled' : ''} aria-label="Další stránka">›</button>`
          : '';
        pata.querySelector('.mrizka-strankovani').hidden = prosle.length <= 50 && naStranku === 50;
        const soucty = souctove.filter(i => !skryte.has(i)).map(i => {
          let s = 0, nasel = false;
          prosle.forEach(r => { const v = hodnota(text(r.cells[i])); if (v !== null) { s += v; nasel = true; } });
          return nasel ? `<span class="mrizka-soucet">${nazvy[i]}: <strong>${s.toLocaleString('cs-CZ', {maximumFractionDigits: 2})}</strong></span>` : '';
        }).join('');
        pata.querySelector('.mrizka-souhrn').innerHTML =
          `<span>Počet: <strong>${prosle.length.toLocaleString('cs-CZ')}</strong>${prosle.length !== puvodni.length ? ` z ${puvodni.length.toLocaleString('cs-CZ')}` : ''}</span>` + soucty;
      }
      const aktivni = filtry.some(Boolean);
      lista.querySelector('[data-akce=vycistit]').hidden = !aktivni;
      lista.querySelector('[data-akce=filtry]').classList.toggle('aktivni', aktivni);
      lista.querySelector('.mrizka-pocet').textContent =
        aktivni ? `Zobrazeno ${videt} z ${puvodni.length}` : (puvodni.length ? `${puvodni.length} záznamů` : '');
      const sl = lista.querySelector('[data-akce=sloupce]');
      sl.textContent = skryte.size ? `Sloupce (${n - skryte.size}/${n})` : 'Sloupce';
      if (typeof vyber === 'function') vyber();
    }

    pata.addEventListener('click', e => {
      const b = e.target.closest('[data-stranka]');
      if (!b || b.disabled) return;
      stranka = +b.dataset.stranka;
      prekreslit();
      tab.scrollIntoView({block: 'nearest'});
    });
    pata.addEventListener('change', e => {
      if (!e.target.matches('[data-strana]')) return;
      naStranku = +e.target.value;
      stranka = 0;
      uloz(klic, {skryte: [...skryte], razeni, strana: naStranku});
      prekreslit();
    });
    rf.addEventListener('input', e => {
      stranka = 0;
      const p = e.target.closest('[data-sloupec]');
      if (!p) return;
      const v = p.value.trim();
      filtry[+p.dataset.sloupec] = v ? (p.tagName === 'SELECT' ? {presne: true, hodnota: v} : {presne: false, hodnota: v.toLowerCase()}) : '';
      prekreslit();
    });

    lista.addEventListener('click', e => {
      const b = e.target.closest('[data-akce]');
      if (!b) return;
      const a = b.dataset.akce;
      if (a === 'filtry') {
        rf.hidden = !rf.hidden;
        b.setAttribute('aria-expanded', String(!rf.hidden));
        if (!rf.hidden) rf.querySelector('input,select')?.focus();
      } else if (a === 'sloupce') {
        menu.hidden = !menu.hidden;
        b.setAttribute('aria-expanded', String(!menu.hidden));
      } else if (a === 'vycistit') {
        filtry.fill('');
        rf.querySelectorAll('input,select').forEach(p => { p.value = ''; });
        prekreslit();
      } else if (a === 'export') {
        exportMenu.hidden = !exportMenu.hidden;
        b.setAttribute('aria-expanded', String(!exportMenu.hidden));
      } else if (a === 'vsechny') {
        boxy().forEach(c => { if (!c.closest('tr').hidden) c.checked = true; });
        vyber();
      } else if (a === 'odznacit') {
        boxy().forEach(c => { c.checked = false; });
        vyber();
      } else if (a === 'vychozi') {
        skryte = new Set(vychoziSkryte);
        Object.keys(sirky).forEach(k => { delete sirky[k]; });
        hlavy.forEach(h => nastavSirku(h, 0));
        pevne();
        uloz(klicSirek, sirky);
        menu.querySelectorAll('input').forEach(c => { c.checked = !skryte.has(+c.value); });
        uloz(klic, {skryte: [...skryte], razeni, strana: naStranku});
        prekreslit();
      }
    });
    menu.addEventListener('change', e => {
      const c = e.target;
      const i = +c.value;
      if (!c.checked && n - skryte.size <= 1) { c.checked = true; return; }   // aspoň jeden sloupec
      c.checked ? skryte.delete(i) : skryte.add(i);
      if (!c.checked && filtry[i]) { filtry[i] = ''; const p = rf.querySelector(`[data-sloupec="${i}"]`); if (p) p.value = ''; }
      uloz(klic, {skryte: [...skryte], razeni, strana: naStranku});
      prekreslit();
    });
    document.addEventListener('click', e => {
      if (exportMenu && !exportMenu.hidden && !e.target.closest('.mrizka-export')) exportMenu.hidden = true;
      if (!menu.hidden && !e.target.closest('.mrizka-sloupce:not(.mrizka-export)')) {
        menu.hidden = true;
        lista.querySelector('[data-akce=sloupce]').setAttribute('aria-expanded', 'false');
      }
    });
    document.addEventListener('keydown', e => { if (e.key === 'Escape') { menu.hidden = true; if (exportMenu) exportMenu.hidden = true; } });

    // --- hromadný výběr (vlastní sloupec nebo existující zaškrtávátka v buňce .vyber, např. poptávky)
    const boxy = () => puvodni.map(r => r.querySelector('td.vyber input[type=checkbox]')).filter(Boolean);
    const oznacene = () => puvodni.filter(r => !r.hidden && r.querySelector('td.vyber input[type=checkbox]:checked'));
    function vyber() {
      const n = oznacene().length;
      puvodni.forEach(r => r.classList.toggle('vybrany', !!r.querySelector('td.vyber input[type=checkbox]:checked')));
      const pole = lista.querySelector('.mrizka-vyber');
      pole.hidden = !druh || n === 0;
      lista.querySelector('.mrizka-oznaceno').textContent = `Označeno ${n}`;
      const vse = tab.querySelector('[data-vybrat-vse]');
      if (vse) {
        const vid = boxy().filter(c => !c.closest('tr').hidden && !c.closest('tr').classList.contains('mrizka-mimo'));
        vse.checked = vid.length > 0 && vid.every(c => c.checked);
        vse.indeterminate = !vse.checked && vid.some(c => c.checked);
      }
      const vsech = puvodni.filter(r => !r.hidden).length;
      const vs = lista.querySelector('[data-akce=vsechny]');
      vs.hidden = !n || n >= vsech;
      vs.textContent = `označit všech ${vsech}`;
      const ex = lista.querySelector('[data-akce=export]');
      if (ex) ex.textContent = n ? `Export (${n})` : 'Export';
    }
    tab.addEventListener('change', e => {
      if (e.target.matches('[data-vybrat-vse]')) {
        boxy().forEach(c => { const r = c.closest('tr'); if (!r.hidden && !r.classList.contains('mrizka-mimo')) c.checked = e.target.checked; });
      }
      if (e.target.closest('td.vyber, th.vyber')) vyber();
    });

    function odeslat(url, pole) {
      const f = document.createElement('form');
      f.method = 'post';
      f.action = url;
      f.hidden = true;
      Object.entries(pole).forEach(([k, v]) => (Array.isArray(v) ? v : [v]).forEach(x => {
        const i = document.createElement('input');
        i.type = 'hidden'; i.name = k; i.value = x;
        f.appendChild(i);
      }));
      document.body.appendChild(f);
      f.submit();
      setTimeout(() => f.remove(), 1000);
    }

    if (exportMenu) exportMenu.addEventListener('click', e => {
      const b = e.target.closest('[data-format]');
      if (!b) return;
      const sl = hlavy.map((h, i) => i).filter(i => !skryte.has(i) && !hlavy[i].classList.contains('vyber') && hlavy[i].textContent.trim());
      const vybrane = oznacene();
      const radky = (vybrane.length ? vybrane : puvodni.filter(r => !r.hidden)).map(r => sl.map(i => {
        const c = r.cells[i];
        return c && c.dataset.export !== undefined ? c.dataset.export : text(c);
      }));
      const titulek = (document.querySelector('main h1')?.textContent || document.title).replace(/\s+/g, ' ').trim();
      odeslat('/hromadne/export', {format: b.dataset.format, nazev: titulek,
        hlavicky: JSON.stringify(sl.map(i => nazvy[i])), radky: JSON.stringify(radky)});
      exportMenu.hidden = true;
    });

    lista.addEventListener('click', e => {
      const b = e.target.closest('[data-hromadna]');
      if (!b) return;
      const a = akce.find(x => x.kod === b.dataset.hromadna);
      const ids = oznacene().map(r => r.dataset.id).filter(Boolean);
      if (!a || !ids.length) return;
      const proved = () => odeslat(`/hromadne/${encodeURIComponent(druh)}/${encodeURIComponent(a.kod)}`,
        {ids, zpet: location.pathname + location.search});
      if (!a.potvrdit) { proved(); return; }
      potvrd(`${a.nazev} – ${ids.length} ${ids.length === 1 ? 'záznam' : (ids.length < 5 ? 'záznamy' : 'záznamů')}`,
        a.potvrdit, a.nevratne, a.nebezpecne, proved);
    });
    vyber();

    prekreslit();
  }

  // potvrzovací okno (bez systémového confirm – jednotný vzhled, u nevratných akcí zaškrtnutí „rozumím“)
  function potvrd(nadpis, text, nevratne, nebezpecne, ok) {
    let d = document.getElementById('mrizka-dialog');
    if (!d) {
      d = document.createElement('dialog');
      d.id = 'mrizka-dialog';
      d.className = 'mrizka-dialog';
      document.body.appendChild(d);
    }
    d.innerHTML = '<h2></h2><p class="text"></p>' +
      (nevratne ? '<label class="zaskrt"><input type="checkbox" data-rozumim> Rozumím, akce je nevratná</label>' : '') +
      '<p class="tlacitka"><button type="button" class="btn ' + (nebezpecne ? 'cerveny' : '') + '" data-ok>Provést</button> ' +
      '<button type="button" class="btn sedy" data-zpet>Zpět</button></p>';
    d.querySelector('h2').textContent = nadpis;
    d.querySelector('.text').textContent = text;
    const tl = d.querySelector('[data-ok]');
    const roz = d.querySelector('[data-rozumim]');
    if (roz) { tl.disabled = true; roz.addEventListener('change', () => { tl.disabled = !roz.checked; }); }
    tl.addEventListener('click', () => { d.close(); ok(); });
    d.querySelector('[data-zpet]').addEventListener('click', () => d.close());
    d.showModal();
  }

  function vse() { document.querySelectorAll('table.seznam').forEach((t, i) => pripravit(t, i)); }
  window.wfMrizka = vse;
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', vse);
  else vse();
})();
