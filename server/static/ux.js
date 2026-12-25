/* Shared screen helpers: table search and sorting, double-submit guard, shortcuts. */
document.addEventListener('DOMContentLoaded', function () {
  var path = location.pathname;
  var NUM = /^\s*(Rs\.?|PKR)?\s*-?[\d,]+(\.\d+)?\s*%?\s*$/i;
  function num(t) { return NUM.test(t) ? parseFloat(t.replace(/[^\d.-]/g, '').replace(/^\./, '')) : null; }
  if (path !== '/pos') document.querySelectorAll('.main-content table').forEach(function (table) {
    var first = table.rows[0];
    if (!first || !first.querySelector('th') || table.querySelector('input,select,textarea,table,[rowspan]')) return;
    var rows = Array.from(table.rows).slice(1).filter(function (r) {
      return !r.querySelector('th,[colspan]') && r.parentNode.tagName !== 'TFOOT';
    });
    if (rows.length < 2) return;
    var wrap = document.createElement('div');
    wrap.className = 'table-wrap';
    table.parentNode.insertBefore(wrap, table);
    wrap.appendChild(table);
    Array.from(first.cells).forEach(function (th, i) {
      var dir = 1;
      th.classList.add('sortable');
      th.tabIndex = 0;
      th.title = 'Sort this column';
      function sort() {
        var body = rows[0].parentNode, mark = rows[rows.length - 1].nextSibling;
        rows.sort(function (a, b) {
          var x = (a.cells[i] || {}).textContent || '', y = (b.cells[i] || {}).textContent || '';
          var nx = num(x), ny = num(y);
          return dir * (nx !== null && ny !== null ? nx - ny : x.trim().localeCompare(y.trim(), undefined, { numeric: true }));
        });
        rows.forEach(function (r) { body.insertBefore(r, mark); });
        dir = -dir;
      }
      th.addEventListener('click', sort);
      th.addEventListener('keydown', function (e) { if (e.key === 'Enter') sort(); });
    });
    if (rows.length >= 8) {
      var box = document.createElement('input');
      box.type = 'search';
      box.className = 'table-filter noprint';
      box.placeholder = 'Filter the rows shown here  ( / )';
      box.addEventListener('input', function () {
        var q = box.value.toLowerCase();
        rows.forEach(function (r) { r.hidden = r.textContent.toLowerCase().indexOf(q) < 0; });
      });
      box.addEventListener('keydown', function (e) { if (e.key === 'Enter') e.preventDefault(); });
      wrap.parentNode.insertBefore(box, wrap);
    }
  });
  window.addEventListener('submit', function (e) {
    var f = e.target;
    if (e.defaultPrevented || (f.method || '').toLowerCase() !== 'post') return;
    if (f.dataset.sent && Date.now() - f.dataset.sent < 4000) { e.preventDefault(); return; }
    f.dataset.sent = Date.now();
  });
  document.addEventListener('keydown', function (e) {
    var typing = /INPUT|TEXTAREA|SELECT/.test(document.activeElement.tagName);
    var sale = document.querySelector('.ribbon-action[href="/pos"]');
    if (e.altKey && e.key.toLowerCase() === 'n' && sale) { e.preventDefault(); location.href = '/pos'; }
    var box = document.querySelector('.table-filter');
    if (e.key === '/' && !typing && box) { e.preventDefault(); box.focus(); }
  });
  var best = null;
  document.querySelectorAll('.ribbon-tab').forEach(function (a) {
    var h = a.getAttribute('href');
    a.classList.remove('active');
    if (h.indexOf('#') < 0 && (h === path || (h !== '/' && path.indexOf(h + '/') === 0)) &&
        (!best || h.length > best.getAttribute('href').length)) best = a;
  });
  if (best) best.classList.add('active');
});

document.addEventListener('DOMContentLoaded',function(){var p=location.pathname,best=null;
document.querySelectorAll('.ribbon-tab,.ribbon-action').forEach(function(a){var h=a.getAttribute('href');
if(h===p||(h!=='/'&&h.indexOf('#')<0&&p.indexOf(h+'/')===0))(a.classList.contains('ribbon-tab')?(best=a):a.classList.add('current'));});
if(best){document.querySelectorAll('.ribbon-tab.active').forEach(function(a){a.classList.remove('active')});best.classList.add('active')}else if(p!=='/')document.querySelectorAll('.ribbon-tab.active').forEach(function(a){a.classList.remove('active')});});
