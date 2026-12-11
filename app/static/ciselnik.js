// Číselníky: tlačítko + vedle výběru přidá novou hodnotu (POST /api/ciselnik/<číselník>) a rovnou ji vybere.
function wfCiselnikOtevri(b) {
  const box = b.parentElement.querySelector('.ciselnik-novy');
  box.hidden = false; b.hidden = true; box.querySelector('input').focus();
}
function wfCiselnikZavri(el) {
  const pole = el.closest('.ciselnik-pole'); const box = pole.querySelector('.ciselnik-novy');
  box.hidden = true; box.querySelector('input').value = ''; box.querySelector('.ciselnik-chyba').textContent = '';
  pole.querySelector('.ciselnik-plus').hidden = false;
}
async function wfCiselnikUloz(el) {
  const pole = el.closest('.ciselnik-pole'); const vstup = pole.querySelector('.ciselnik-novy input');
  const chyba = pole.querySelector('.ciselnik-chyba'); const nazev = vstup.value.trim();
  if (nazev.length < 2) { chyba.textContent = 'Zadejte název.'; return; }
  try {
    const r = await fetch('/api/ciselnik/' + pole.dataset.ciselnik, {method: 'POST',
      headers: {'Content-Type': 'application/json'}, body: JSON.stringify({nazev})});
    const d = await r.json();
    if (!r.ok) { chyba.textContent = d.detail || 'Nepodařilo se uložit.'; return; }
    const sel = pole.querySelector('select');
    if (!sel) {                                   // vícenásobný výběr (zaškrtávací políčka)
      const box = pole.querySelector('.ciselnik-volby');
      let cb = [...box.querySelectorAll('input')].find(i => i.value == d.id);
      if (!cb) {
        const l = document.createElement('label'); cb = document.createElement('input');
        cb.type = 'checkbox'; cb.name = pole.dataset.jmeno; cb.value = d.id; l.append(cb, d.nazev); box.append(l);
      }
      cb.checked = true; wfCiselnikZavri(el); return;
    }
    let opt = [...sel.options].find(o => o.value == d.id);
    if (!opt) { opt = new Option(d.nazev, d.id); sel.add(opt); }
    sel.value = d.id; sel.dispatchEvent(new Event('change'));
    wfCiselnikZavri(el);
  } catch (e) { chyba.textContent = 'Spojení selhalo, zkuste to znovu.'; }
}
