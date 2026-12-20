/* Správa → Vzhled aplikace: živý náhled proměnných --v-… a propojení výběru barvy s textovým polem. */
(function () {
  const formular = document.getElementById('vzhled-formular');
  if (!formular) return;
  const koren = document.documentElement.style;
  function pouzij(pole) {
    let v = pole.value.trim();
    const druh = pole.dataset.druh;
    if (druh === 'barva' && !/^#[0-9a-f]{6}$/i.test(v)) v = '';
    if (druh === 'px') { const x = parseFloat(v.replace(',', '.')); v = isNaN(x) || x < 9 || x > 40 ? '' : x + 'px'; }
    if (!v) v = pole.dataset.vychozi + (druh === 'px' ? 'px' : '');      // prázdné = výchozí
    koren.setProperty(pole.dataset.promenna, v);
    if (druh === 'barva') {
      const vyber = formular.querySelector(`[data-barva-pro="${pole.id}"]`);
      if (vyber) vyber.value = v;
    }
  }
  formular.addEventListener('input', e => {
    const t = e.target;
    if (t.dataset.barvaPro) {
      const pole = document.getElementById(t.dataset.barvaPro);
      pole.value = t.value;
      pouzij(pole);
    } else if (t.dataset.promenna) pouzij(t);
  });
  formular.addEventListener('change', e => { if (e.target.dataset.promenna) pouzij(e.target); });
})();
