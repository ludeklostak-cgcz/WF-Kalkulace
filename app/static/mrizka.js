/* Mřížka – řazení, filtry a volba sloupců pro všechny seznamy (table.seznam).
   Řádek záhlaví = první řádek tabulky se samými <th>. Tabulka s colspan/rowspan v datech (sekce, matice) se nemění.
   Volitelné:  <table data-mrizka="ne">       vypnout úplně
               <th data-skryty>               sloupec je ve výchozím stavu skrytý (uživatel ho může zapnout)
               <th data-razeni="ne">          sloupec nejde řadit / filtrovat (např. akce)
               <td data-hodnota="…">          hodnota pro řazení a filtr místo textu buňky
   Skryté sloupce a řazení si pamatuje prohlížeč (localStorage) pro danou stránku a tabulku. */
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
    const n = hlavy.length;
    const data = radky.slice(iz + 1);
    const prazdne = data.filter(r => r.cells.length === 1 && r.cells[0].colSpan > 1);
    const telo = data.filter(r => !prazdne.includes(r));
    if (telo.some(r => r.cells.length !== n || Array.from(r.cells).some(c => c.colSpan > 1 || c.rowSpan > 1 || c.tagName === 'TH'))) return;
    if (n < 2) return;
    tab.dataset.mrizkaHotovo = '1';

    const klic = 'wf-mrizka:' + location.pathname + ':' + (tab.id || poradi);
    const stav = Object.assign({skryte: null, razeni: null}, ulozene(klic));
    const vychoziSkryte = hlavy.map((h, i) => h.hasAttribute('data-skryty') ? i : -1).filter(i => i >= 0);
    let skryte = new Set(Array.isArray(stav.skryte) ? stav.skryte.filter(i => i < n) : vychoziSkryte);
    let razeni = stav.razeni && stav.razeni.sloupec < n ? stav.razeni : null;   // {sloupec, smer: 1 | -1}
    const filtry = new Array(n).fill('');
    const puvodni = telo.slice();
    const nazvy = hlavy.map(h => h.textContent.replace(/\s+/g, ' ').trim() || '(bez názvu)');
    const lzeRadit = hlavy.map(h => h.dataset.razeni !== 'ne' && h.textContent.trim() !== '');

    // --- lišta nad tabulkou
    const velka = telo.length >= 5 || vychoziSkryte.length > 0;
    const lista = document.createElement('div');
    lista.className = 'mrizka-lista';
    lista.innerHTML =
      '<button type="button" class="btn sedy maly" data-akce="filtry" aria-expanded="false">Filtry</button>' +
      '<span class="mrizka-sloupce"><button type="button" class="btn sedy maly" data-akce="sloupce" aria-expanded="false">Sloupce</button>' +
      '<div class="mrizka-menu" hidden></div></span>' +
      '<button type="button" class="odkaz" data-akce="vycistit" hidden>Zrušit filtry</button>' +
      '<span class="mrizka-pocet napoveda" aria-live="polite"></span>';
    const obal = tab.closest('.tabulka') || tab;
    if (velka) obal.parentNode.insertBefore(lista, obal);
    const menu = lista.querySelector('.mrizka-menu');
    menu.innerHTML = nazvy.map((t, i) => !hlavy[i].textContent.trim() ? '' :      // výběr řádků apod. – vždy vidět
      `<label class="zaskrt"><input type="checkbox" value="${i}" ${skryte.has(i) ? '' : 'checked'}> ${t.replace(/</g, '&lt;')}</label>`).join('') +
      '<button type="button" class="odkaz" data-akce="vychozi">Výchozí sloupce</button>';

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
        if (!razeni || razeni.sloupec !== i) razeni = {sloupec: i, smer: 1};
        else if (razeni.smer === 1) razeni.smer = -1;
        else razeni = null;
        uloz(klic, {skryte: [...skryte], razeni});
        prekreslit();
      };
      h.addEventListener('click', e => { if (!e.target.closest('a,button,input,select,label')) prepni(); });
      h.addEventListener('keydown', e => { if (e.key === 'Enter' || e.key === ' ') { e.preventDefault(); prepni(); } });
    });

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
      serazene.forEach(r => {
        const ok = filtry.every((f, i) => {
          if (!f) return true;
          const t = text(r.cells[i]);
          return f.presne ? t === f.hodnota : t.toLowerCase().includes(f.hodnota);
        });
        r.hidden = !ok;
        if (ok) videt++;
      });
      const aktivni = filtry.some(Boolean);
      lista.querySelector('[data-akce=vycistit]').hidden = !aktivni;
      lista.querySelector('[data-akce=filtry]').classList.toggle('aktivni', aktivni);
      lista.querySelector('.mrizka-pocet').textContent =
        aktivni ? `Zobrazeno ${videt} z ${puvodni.length}` : (puvodni.length ? `${puvodni.length} záznamů` : '');
      const sl = lista.querySelector('[data-akce=sloupce]');
      sl.textContent = skryte.size ? `Sloupce (${n - skryte.size}/${n})` : 'Sloupce';
    }

    rf.addEventListener('input', e => {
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
      } else if (a === 'vychozi') {
        skryte = new Set(vychoziSkryte);
        menu.querySelectorAll('input').forEach(c => { c.checked = !skryte.has(+c.value); });
        uloz(klic, {skryte: [...skryte], razeni});
        prekreslit();
      }
    });
    menu.addEventListener('change', e => {
      const c = e.target;
      const i = +c.value;
      if (!c.checked && n - skryte.size <= 1) { c.checked = true; return; }   // aspoň jeden sloupec
      c.checked ? skryte.delete(i) : skryte.add(i);
      if (!c.checked && filtry[i]) { filtry[i] = ''; const p = rf.querySelector(`[data-sloupec="${i}"]`); if (p) p.value = ''; }
      uloz(klic, {skryte: [...skryte], razeni});
      prekreslit();
    });
    document.addEventListener('click', e => {
      if (!menu.hidden && !e.target.closest('.mrizka-sloupce')) {
        menu.hidden = true;
        lista.querySelector('[data-akce=sloupce]').setAttribute('aria-expanded', 'false');
      }
    });
    document.addEventListener('keydown', e => { if (e.key === 'Escape') menu.hidden = true; });

    prekreslit();
  }

  function vse() { document.querySelectorAll('table.seznam').forEach((t, i) => pripravit(t, i)); }
  window.wfMrizka = vse;
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', vse);
  else vse();
})();
