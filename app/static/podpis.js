/* Podpis prstem / myší do canvasu (předávací protokol, dodací list) + mazání fotek. */
(function () {
  const form = document.getElementById('protokol-form');
  if (!form) return;
  const plochy = [];
  form.querySelectorAll('canvas[data-podpis]').forEach(function (c) {
    const ctx = c.getContext('2d');
    const stav = {zmena: false, kresli: false, prazdny: true};
    function velikost() {
      const r = c.getBoundingClientRect(), d = window.devicePixelRatio || 1;
      const obr = stav.prazdny ? null : c.toDataURL();
      c.width = Math.round(r.width * d); c.height = Math.round(r.height * d);
      ctx.setTransform(d, 0, 0, d, 0, 0);
      ctx.lineWidth = 2.4; ctx.lineCap = 'round'; ctx.lineJoin = 'round'; ctx.strokeStyle = '#13293d';
      if (obr) nakresli(obr);
    }
    function nakresli(src) {
      const img = new Image();
      img.onload = function () { const r = c.getBoundingClientRect();
        const k = Math.min(r.width / img.width, r.height / img.height, 1);
        ctx.drawImage(img, 0, 0, img.width * k, img.height * k); };
      img.src = src; stav.prazdny = false; c.parentElement.classList.add('podepsano');
    }
    function bod(e) { const r = c.getBoundingClientRect(); return [e.clientX - r.left, e.clientY - r.top]; }
    c.addEventListener('pointerdown', function (e) { e.preventDefault(); c.setPointerCapture(e.pointerId);
      stav.kresli = true; const [x, y] = bod(e); ctx.beginPath(); ctx.moveTo(x, y); ctx.lineTo(x + 0.1, y + 0.1); ctx.stroke(); });
    c.addEventListener('pointermove', function (e) { if (!stav.kresli) return; e.preventDefault();
      const [x, y] = bod(e); ctx.lineTo(x, y); ctx.stroke();
      stav.zmena = true; stav.prazdny = false; c.parentElement.classList.add('podepsano'); });
    ['pointerup', 'pointercancel', 'pointerleave'].forEach(function (t) { c.addEventListener(t, function () { stav.kresli = false; }); });
    c.style.touchAction = 'none';
    velikost();
    if (c.dataset.puvodni) nakresli(c.dataset.puvodni);
    window.addEventListener('resize', velikost);
    plochy.push({c: c, stav: stav, vstup: form.querySelector('input[name="' + c.dataset.podpis + '"]')});
    const smaz = form.querySelector('[data-smazat-podpis="' + c.dataset.podpis + '"]');
    if (smaz) smaz.addEventListener('click', function () {
      ctx.clearRect(0, 0, c.width, c.height); stav.prazdny = true; stav.zmena = false;
      c.parentElement.classList.remove('podepsano');
      plochy.find(p => p.c === c).vstup.value = 'smazat';
    });
  });
  form.addEventListener('submit', function () {           // běží před fotky.js (posluchač na dokumentu)
    plochy.forEach(function (p) {
      if (p.stav.zmena && !p.stav.prazdny) {
        // ořez na rozumnou velikost: max. šířka 700 px
        const k = Math.min(1, 700 / p.c.width), t = document.createElement('canvas');
        t.width = Math.round(p.c.width * k); t.height = Math.round(p.c.height * k);
        t.getContext('2d').drawImage(p.c, 0, 0, t.width, t.height);
        p.vstup.value = t.toDataURL('image/png');
      }
    });
  });
  form.querySelectorAll('[data-smazat-foto]').forEach(function (b) {
    b.addEventListener('click', async function () {
      if (!confirm('Odebrat fotku?')) return;
      const r = await fetch(b.dataset.smazatFoto, {method: 'POST', credentials: 'same-origin'});
      if (r.ok) location.reload(); else alert('Fotku se nepodařilo odebrat (' + r.status + ').');
    });
  });
})();
