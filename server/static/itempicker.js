/* NOOR POS - type-to-search item picker (keeps pages fast with very large item lists). */
(function () {
  function debounce(fn, ms) { let t; return function () { const a = arguments, c = this; clearTimeout(t); t = setTimeout(() => fn.apply(c, a), ms); }; }
  function attach(box, onPick, onClear) {
    box.setAttribute('autocomplete', 'off');
    const list = document.createElement('div'); list.className = 'ipick-list'; list.hidden = true;
    box.parentNode.style.position = 'relative'; box.after(list);
    const search = debounce(async function () {
      const q = box.value.trim();
      if (q.length < 2) { list.hidden = true; return; }
      let data = [];
      try { data = await (await fetch('/api/items?q=' + encodeURIComponent(q), { credentials: 'same-origin' })).json(); } catch (e) { data = []; }
      list.innerHTML = '';
      (data || []).slice(0, 15).forEach(function (it) {
        const d = document.createElement('div');
        d.textContent = (it.code ? it.code + ' \u00b7 ' : '') + it.name + (it.generic ? ' (' + it.generic + ')' : '');
        d.addEventListener('mousedown', function (e) { e.preventDefault(); box.value = it.name; list.hidden = true; onPick(it); });
        list.appendChild(d);
      });
      list.hidden = !list.children.length;
    }, 200);
    box.addEventListener('input', function () { if (onClear) onClear(); search(); });
    box.addEventListener('blur', function () { setTimeout(function () { list.hidden = true; }, 150); });
  }
  function upgradeSelect(sel) {
    if (sel.dataset.upgraded) return; sel.dataset.upgraded = '1';
    const first = sel.querySelector('option'); const required = sel.required;
    const box = document.createElement('input'); box.type = 'search'; box.placeholder = 'Type to search item name, code or generic\u2026'; box.style.minWidth = '260px';
    sel.style.display = 'none'; sel.required = false; sel.innerHTML = '<option value=""></option>';
    sel.after(box);
    attach(box, function (it) { sel.innerHTML = ''; sel.add(new Option(it.name, it.id, true, true)); box.setCustomValidity(''); },
      function () { sel.innerHTML = '<option value=""></option>'; if (required) box.setCustomValidity('Choose an item from the list'); });
    if (required) box.setCustomValidity('Choose an item from the list');
  }
  function init() { document.querySelectorAll('select[data-item-picker]').forEach(upgradeSelect); }
  window.NoorItemPicker = { attach: attach, init: init };
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
