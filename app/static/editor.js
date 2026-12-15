/* Jednoduchý editor formátovaného textu (WYSIWYG) pro <textarea data-editor>.
   Tučné, kurzíva, podtržení, velikost písma, barva textu, odkaz (text + adresa, úprava a odebrání), zarovnání,
   odrážky a číslování, nadpis, zrušit formát. Adresy a e-maily ve vloženém textu se samy změní na odkazy.
   Obsah se ukládá jako HTML do původního pole (server ho pročistí – app/aktivity.cisty_html). */
(function () {
  const BARVY = ['#1d2733', '#c62828', '#a86400', '#0e8a85', '#0f70b7', '#6a3db8', '#5d6b7b'];
  const TLACITKA = [
    ['bold', '<b>B</b>', 'Tučně (Ctrl+B)'], ['italic', '<i>I</i>', 'Kurzíva (Ctrl+I)'], ['underline', '<u>U</u>', 'Podtržení (Ctrl+U)'],
    ['|'], ['barva', '<span class="ed-barva-ikona">A</span>', 'Barva textu'], ['odkaz', '🔗', 'Odkaz (vložit / upravit)'],
    ['|'], ['justifyLeft', '⯇', 'Zarovnat vlevo'], ['justifyCenter', '≡', 'Na střed'], ['justifyRight', '⯈', 'Zarovnat vpravo'],
    ['|'], ['insertUnorderedList', '•', 'Odrážky'], ['insertOrderedList', '1.', 'Číslování'], ['nadpis', 'H', 'Nadpis'],
    ['|'], ['removeFormat', '⌫', 'Zrušit formátování']];

  // „www.firma.cz“ → https://www.firma.cz, „jan@firma.cz“ → mailto:, „+420 777…“ → tel:; nic jiného
  function adresa(v) {
    v = (v || '').trim();
    if (!v) return '';
    if (/^(https?:|mailto:|tel:)/i.test(v)) return v;
    if (/^[^@\s]+@[^@\s]+\.[a-z]{2,}$/i.test(v)) return 'mailto:' + v;
    if (/^\+?[\d\s]{6,}$/.test(v)) return 'tel:' + v.replace(/\s/g, '');
    if (/^[\w-]+(\.[\w-]+)+(\/\S*)?$/.test(v)) return 'https://' + v;
    return '';
  }
  function odkazy(html) {                                  // v prostém textu (už escapovaném) udělá z adres odkazy
    return html.replace(/\b(https?:\/\/[^\s<]+[^\s<.,;:!?)]|www\.[^\s<]+[^\s<.,;:!?)]|[\w.+-]+@[\w-]+(\.[\w-]+)+)/g,
      m => `<a href="${adresa(m)}">${m}</a>`);
  }
  function escHtml(t) { return t.replace(/&/g, '&amp;').replace(/</g, '&lt;').replace(/>/g, '&gt;'); }

  function postav(ta) {
    if (ta.dataset.editorHotovo) return;
    ta.dataset.editorHotovo = '1';
    const obal = document.createElement('div');
    obal.className = 'editor';
    const lista = document.createElement('div');
    lista.className = 'editor-lista';
    lista.setAttribute('role', 'toolbar');
    TLACITKA.forEach(([cmd, ikona, titulek]) => {
      if (cmd === '|') { const s = document.createElement('span'); s.className = 'editor-oddel'; lista.appendChild(s); return; }
      const b = document.createElement('button');
      b.type = 'button'; b.className = 'editor-tl'; b.innerHTML = ikona; b.title = titulek; b.dataset.cmd = cmd;
      b.setAttribute('aria-label', titulek);
      lista.appendChild(b);
    });
    const paleta = document.createElement('div');
    paleta.className = 'editor-paleta';
    paleta.hidden = true;
    BARVY.forEach(c => {
      const b = document.createElement('button');
      b.type = 'button'; b.style.background = c; b.dataset.barva = c; b.title = c; b.setAttribute('aria-label', 'Barva ' + c);
      paleta.appendChild(b);
    });
    lista.appendChild(paleta);
    const odkazPole = document.createElement('span');
    odkazPole.className = 'editor-odkaz';
    odkazPole.hidden = true;
    odkazPole.innerHTML = '<input type="text" data-text placeholder="Text odkazu (nepovinné)" aria-label="Text odkazu">' +
      '<input type="text" data-url placeholder="Adresa: www…, e-mail, telefon" aria-label="Adresa odkazu">' +
      '<button type="button" class="editor-tl" data-vlozit>Vložit</button>' +
      '<button type="button" class="editor-tl" data-odebrat-odkaz title="Odebrat odkaz (text zůstane)">Odebrat</button>';
    lista.appendChild(odkazPole);
    // velikost písma
    const velikost = document.createElement('select');
    velikost.className = 'editor-velikost'; velikost.title = 'Velikost písma'; velikost.setAttribute('aria-label', 'Velikost písma');
    velikost.innerHTML = '<option value="">Velikost</option>' + [[11, 'Malé'], [13, 'Normální'], [15, 'Střední'],
      [18, 'Velké'], [22, 'Největší']].map(([v, t]) => `<option value="${v}">${t} (${v} px)</option>`).join('');
    lista.insertBefore(velikost, lista.querySelector('[data-cmd=barva]'));
    // obrázky (jen u polí s data-editor-obrazky = adresa pro nahrání, např. podpis v e-mailech)
    const urlObrazku = ta.dataset.editorObrazky;
    let obrPanel = null, vybranyObr = null, souborObr = null;
    if (urlObrazku) {
      const b = document.createElement('button');
      b.type = 'button'; b.className = 'editor-tl'; b.innerHTML = '🖼'; b.title = 'Vložit obrázek (logo, fotku)';
      b.dataset.cmd = 'obrazek'; b.setAttribute('aria-label', b.title);
      lista.insertBefore(b, paleta);
      souborObr = document.createElement('input');
      souborObr.type = 'file'; souborObr.accept = 'image/png,image/jpeg,image/gif'; souborObr.hidden = true;
      obal.appendChild(souborObr);
      obrPanel = document.createElement('span');
      obrPanel.className = 'editor-obr'; obrPanel.hidden = true;
      obrPanel.innerHTML = 'Šířka obrázku: ' + [60, 100, 140, 180, 240, 320].map(w =>
        `<button type="button" class="editor-tl" data-sirka="${w}">${w}</button>`).join('') +
        '<button type="button" class="editor-tl" data-sirka="0" title="Původní velikost">orig.</button>' +
        '<button type="button" class="editor-tl" data-odebrat-obr title="Odebrat obrázek">✕</button>';
      lista.appendChild(obrPanel);
    }
    const plocha = document.createElement('div');
    plocha.className = 'editor-plocha';
    plocha.contentEditable = !ta.disabled && !ta.closest('fieldset[disabled]');
    plocha.setAttribute('role', 'textbox');
    plocha.setAttribute('aria-multiline', 'true');
    const v = ta.value.trim();
    plocha.innerHTML = v.includes('<') ? v : escHtml(v).replace(/\n/g, '<br>');
    if (ta.placeholder) plocha.dataset.placeholder = ta.placeholder;
    ta.hidden = true;
    ta.after(obal);
    obal.append(lista, plocha);
    if (plocha.contentEditable !== 'true') lista.hidden = true;

    let vyber = null;
    const ulozVyber = () => { const s = getSelection(); if (s.rangeCount && plocha.contains(s.anchorNode)) vyber = s.getRangeAt(0).cloneRange(); };
    const obnovVyber = () => { if (vyber) { const s = getSelection(); s.removeAllRanges(); s.addRange(vyber); } };
    plocha.addEventListener('keyup', ulozVyber);
    plocha.addEventListener('mouseup', ulozVyber);
    plocha.addEventListener('input', () => { ta.value = plocha.innerHTML; });
    lista.addEventListener('mousedown', e => { if (e.target.closest('button')) e.preventDefault(); });   // nezrušit výběr
    odkazPole.querySelectorAll('input').forEach(i => i.addEventListener('keydown', e => {
      if (e.key === 'Enter') { e.preventDefault(); odkazPole.querySelector('[data-vlozit]').click(); }
      if (e.key === 'Escape') { odkazPole.hidden = true; plocha.focus(); }
    }));
    let upravovanyOdkaz = null;
    const odkazVeVyberu = () => {
      if (!vyber) return null;
      let n = vyber.commonAncestorContainer;
      if (n.nodeType === 3) n = n.parentNode;
      const a = n.closest && n.closest('a');
      return a && plocha.contains(a) ? a : null;
    };
    velikost.addEventListener('mousedown', ulozVyber);
    velikost.addEventListener('change', () => {
      const px = velikost.value;
      velikost.value = '';
      if (!px) return;
      plocha.focus(); obnovVyber();
      if (getSelection().isCollapsed) return;
      document.execCommand('styleWithCSS', false, false);
      document.execCommand('fontSize', false, '7');
      plocha.querySelectorAll('font[size="7"]').forEach(f => {
        const sp = document.createElement('span');
        sp.style.fontSize = px + 'px';
        sp.append(...f.childNodes);
        sp.querySelectorAll('span').forEach(x => { x.style.fontSize = ''; if (!x.getAttribute('style')) x.replaceWith(...x.childNodes); });
        f.replaceWith(sp);
      });
      ta.value = plocha.innerHTML; ulozVyber();
    });
    const synchronizuj = () => { ta.value = plocha.innerHTML; };
    if (urlObrazku) {
      plocha.addEventListener('click', e => {
        const img = e.target.closest('img');
        plocha.querySelectorAll('img.ed-vybrany').forEach(i => { if (i !== img) i.classList.remove('ed-vybrany'); });
        vybranyObr = img || null;
        if (img) img.classList.add('ed-vybrany');
        obrPanel.hidden = !img;
      });
      souborObr.addEventListener('change', async () => {
        const f = souborObr.files[0];
        souborObr.value = '';
        if (!f) return;
        const d = new FormData(); d.append('soubor', f);
        try {
          const r = await fetch(urlObrazku, {method: 'POST', body: d, credentials: 'same-origin', headers: {'X-WFK-Fetch': '1'}});
          const j = await r.json().catch(() => ({}));
          if (!r.ok || !j.url) { alertText(j); return; }
          plocha.focus(); obnovVyber();
          document.execCommand('insertHTML', false, `<img src="${escHtml(j.url)}" alt="" width="160">`);
          synchronizuj();
        } catch (err) { alertText({}); }
      });
      obrPanel.addEventListener('click', e => {
        const b = e.target.closest('button');
        if (!b || !vybranyObr) return;
        e.stopPropagation();
        if (b.hasAttribute('data-odebrat-obr')) { vybranyObr.remove(); vybranyObr = null; obrPanel.hidden = true; }
        else if (b.dataset.sirka === '0') { vybranyObr.removeAttribute('width'); vybranyObr.removeAttribute('height'); }
        else { vybranyObr.setAttribute('width', b.dataset.sirka); vybranyObr.removeAttribute('height'); }
        synchronizuj();
      });
    }
    function alertText(j) {
      let m = obal.querySelector('.editor-chyba');
      if (!m) { m = document.createElement('div'); m.className = 'chyba-text editor-chyba'; m.setAttribute('role', 'alert'); obal.appendChild(m); }
      const det = j && (j.chyba || j.detail);
      m.textContent = (typeof det === 'string' && det) || 'Obrázek se nepodařilo nahrát (PNG, JPG nebo GIF do 3 MB).';
      setTimeout(() => m.remove(), 6000);
    }
    lista.addEventListener('click', e => {
      const b = e.target.closest('button');
      if (!b || b.closest('.editor-obr')) return;
      if (b.dataset.cmd === 'obrazek') { ulozVyber(); souborObr.click(); return; }
      if (b.closest('.editor-odkaz') && !b.hasAttribute('data-vlozit') && !b.hasAttribute('data-odebrat-odkaz')) return;
      plocha.focus();
      obnovVyber();
      if (b.dataset.barva) { document.execCommand('styleWithCSS', false, true); document.execCommand('foreColor', false, b.dataset.barva); paleta.hidden = true; }
      else if (b.dataset.cmd === 'barva') { paleta.hidden = !paleta.hidden; return; }
      else if (b.dataset.cmd === 'odkaz') {
        odkazPole.hidden = !odkazPole.hidden;
        if (!odkazPole.hidden) {
          upravovanyOdkaz = odkazVeVyberu();
          const it = odkazPole.querySelector('[data-text]'), iu = odkazPole.querySelector('[data-url]');
          it.value = upravovanyOdkaz ? upravovanyOdkaz.textContent : (vyber ? vyber.toString() : '');
          iu.value = upravovanyOdkaz ? upravovanyOdkaz.getAttribute('href').replace(/^mailto:/, '') : '';
          odkazPole.querySelector('[data-odebrat-odkaz]').hidden = !upravovanyOdkaz;
          (it.value ? iu : it).focus();
        }
        return;
      } else if (b.hasAttribute('data-odebrat-odkaz')) {
        odkazPole.hidden = true;
        if (upravovanyOdkaz) upravovanyOdkaz.replaceWith(...upravovanyOdkaz.childNodes);
      } else if (b.hasAttribute('data-vlozit')) {
        const url = adresa(odkazPole.querySelector('[data-url]').value);
        const text = odkazPole.querySelector('[data-text]').value.trim();
        odkazPole.hidden = true;
        if (url) {
          if (upravovanyOdkaz) { upravovanyOdkaz.setAttribute('href', url); if (text && text !== upravovanyOdkaz.textContent) upravovanyOdkaz.textContent = text; }
          else if (!getSelection().isCollapsed && (!text || text === getSelection().toString())) document.execCommand('createLink', false, url);
          else document.execCommand('insertHTML', false, `<a href="${escHtml(url)}">${escHtml(text || url.replace(/^(mailto:|tel:)/, ''))}</a>`);
        }
      } else if (b.dataset.cmd === 'nadpis') document.execCommand('formatBlock', false, 'h4');
      else { document.execCommand('styleWithCSS', false, false); document.execCommand(b.dataset.cmd, false, null); }
      ta.value = plocha.innerHTML;
      ulozVyber();
    });
    plocha.addEventListener('paste', e => {                 // vložit jako prostý text (bez cizích stylů)
      e.preventDefault();
      const t = (e.clipboardData || window.clipboardData).getData('text/plain');
      document.execCommand('insertHTML', false, odkazy(escHtml(t)).replace(/\n/g, '<br>'));
    });
    const form = ta.form;
    if (form) form.addEventListener('submit', () => {
      plocha.querySelectorAll('img.ed-vybrany').forEach(i => i.classList.remove('ed-vybrany'));
      ta.value = plocha.innerHTML.trim() === '<br>' ? '' : plocha.innerHTML;
    });
  }

  function vse() { document.querySelectorAll('textarea[data-editor]').forEach(postav); }
  window.wfEditor = vse;
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', vse); else vse();
})();
