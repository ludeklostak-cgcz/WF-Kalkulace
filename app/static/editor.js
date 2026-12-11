/* Jednoduchý editor formátovaného textu (WYSIWYG) pro <textarea data-editor>.
   Tučné, kurzíva, podtržení, barva textu, odkaz, zarovnání, odrážky a číslování, nadpis, zrušit formát.
   Obsah se ukládá jako HTML do původního pole (server ho pročistí – app/aktivity.cisty_html). */
(function () {
  const BARVY = ['#1d2733', '#c62828', '#a86400', '#0e8a85', '#0f70b7', '#6a3db8', '#5d6b7b'];
  const TLACITKA = [
    ['bold', '<b>B</b>', 'Tučně (Ctrl+B)'], ['italic', '<i>I</i>', 'Kurzíva (Ctrl+I)'], ['underline', '<u>U</u>', 'Podtržení (Ctrl+U)'],
    ['|'], ['barva', '<span class="ed-barva-ikona">A</span>', 'Barva textu'], ['odkaz', '🔗', 'Vložit odkaz'],
    ['|'], ['justifyLeft', '⯇', 'Zarovnat vlevo'], ['justifyCenter', '≡', 'Na střed'], ['justifyRight', '⯈', 'Zarovnat vpravo'],
    ['|'], ['insertUnorderedList', '•', 'Odrážky'], ['insertOrderedList', '1.', 'Číslování'], ['nadpis', 'H', 'Nadpis'],
    ['|'], ['removeFormat', '⌫', 'Zrušit formátování']];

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
    odkazPole.innerHTML = '<input type="url" placeholder="https://…" aria-label="Adresa odkazu"><button type="button" class="editor-tl" data-vlozit>Vložit</button>';
    lista.appendChild(odkazPole);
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
    odkazPole.querySelector('input').addEventListener('keydown', e => {
      if (e.key === 'Enter') { e.preventDefault(); odkazPole.querySelector('[data-vlozit]').click(); }
      if (e.key === 'Escape') { odkazPole.hidden = true; plocha.focus(); }
    });
    lista.addEventListener('click', e => {
      const b = e.target.closest('button');
      if (!b) return;
      if (b.closest('.editor-odkaz') && !b.hasAttribute('data-vlozit')) return;
      plocha.focus();
      obnovVyber();
      if (b.dataset.barva) { document.execCommand('styleWithCSS', false, true); document.execCommand('foreColor', false, b.dataset.barva); paleta.hidden = true; }
      else if (b.dataset.cmd === 'barva') { paleta.hidden = !paleta.hidden; return; }
      else if (b.dataset.cmd === 'odkaz') {
        odkazPole.hidden = !odkazPole.hidden;
        if (!odkazPole.hidden) { const i = odkazPole.querySelector('input'); i.value = 'https://'; i.focus(); }
        return;
      } else if (b.hasAttribute('data-vlozit')) {
        const url = odkazPole.querySelector('input').value.trim();
        odkazPole.hidden = true;
        if (url && /^(https?:|mailto:|tel:)/i.test(url)) {
          if (getSelection().isCollapsed) document.execCommand('insertHTML', false, `<a href="${escHtml(url)}">${escHtml(url)}</a>`);
          else document.execCommand('createLink', false, url);
        }
      } else if (b.dataset.cmd === 'nadpis') document.execCommand('formatBlock', false, 'h4');
      else { document.execCommand('styleWithCSS', false, false); document.execCommand(b.dataset.cmd, false, null); }
      ta.value = plocha.innerHTML;
      ulozVyber();
    });
    plocha.addEventListener('paste', e => {                 // vložit jako prostý text (bez cizích stylů)
      e.preventDefault();
      const t = (e.clipboardData || window.clipboardData).getData('text/plain');
      document.execCommand('insertHTML', false, escHtml(t).replace(/\n/g, '<br>'));
    });
    const form = ta.form;
    if (form) form.addEventListener('submit', () => { ta.value = plocha.innerHTML.trim() === '<br>' ? '' : plocha.innerHTML; });
  }

  function vse() { document.querySelectorAll('textarea[data-editor]').forEach(postav); }
  window.wfEditor = vse;
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', vse); else vse();
})();
