/* Zmenšení fotek z tabletu / telefonu před nahráním (delší strana max. 2560 px, JPEG 85 %).
   Formulář s atributem data-zmensit-fotky se odešle přes fetch se zmenšenými obrázky. */
(function () {
  async function zmensi(soubor) {
    if (!soubor.type.startsWith('image/') || soubor.type === 'image/gif') return soubor;
    try {
      const bmp = await createImageBitmap(soubor, {imageOrientation: 'from-image'});
      const k = Math.min(1, 2560 / Math.max(bmp.width, bmp.height));
      if (k === 1 && soubor.size < 3e6) return soubor;
      const c = document.createElement('canvas');
      c.width = Math.round(bmp.width * k); c.height = Math.round(bmp.height * k);
      c.getContext('2d').drawImage(bmp, 0, 0, c.width, c.height);
      const blob = await new Promise(function (r) { c.toBlob(r, 'image/jpeg', 0.85); });
      return blob ? new File([blob], soubor.name.replace(/\.[^.]+$/, '') + '.jpg', {type: 'image/jpeg'}) : soubor;
    } catch (e) { return soubor; }          // starší prohlížeč – pošle se originál
  }
  document.addEventListener('submit', async function (e) {
    const form = e.target;
    if (!form.matches('form[data-zmensit-fotky]') || form.dataset.odesila) return;
    e.preventDefault();
    form.dataset.odesila = '1';
    const tlacitko = form.querySelector('button, label.btn');
    if (tlacitko) tlacitko.classList.add('nahravam');
    const data = new FormData(form);
    const vstupy = Array.from(form.querySelectorAll('input[type=file]'));
    vstupy.forEach(function (v) { data.delete(v.name); });
    for (const v of vstupy) for (const f of v.files) data.append(v.name, await zmensi(f));
    try {
      const r = await fetch(form.action, {method: 'POST', body: data, credentials: 'same-origin'});
      if (!r.ok) { alert('Nahrání se nepovedlo (' + r.status + ').'); delete form.dataset.odesila; if (tlacitko) tlacitko.classList.remove('nahravam'); return; }
      location.href = r.url + (form.dataset.kotva || '');
    } catch (err) { alert('Nahrání se nepovedlo: ' + err.message); delete form.dataset.odesila; }
  });
})();
