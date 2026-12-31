/* Tunefetch WebStation - front-end logic (vanilla JS, no inline handlers for CSP).
   Written in conservative ES5: no NodeList.forEach, no arrow functions, defensive
   element binding, and every failure surfaces in the on-page error banner. */
(function () {
  'use strict';
  var state = {
    jobId: null,
    pollTimer: null,
    dlTimer: null,
    sources: [],
    items: [],
    selected: {},        /* search result keys -> true */
    cartSelected: {}     /* cart row idx -> true */
  };

  /* ---------- helpers ---------- */
  function $(id) { return document.getElementById(id); }
  function el(tag, cls, text) {
    var node = document.createElement(tag);
    if (cls) node.className = cls;
    if (text !== undefined) node.textContent = text;
    return node;
  }
  function showError(msg) {
    var box = $('js-error');
    if (!box) { window.alert('页面脚本出错: ' + msg); return; }
    box.hidden = false;
    box.textContent = '页面脚本出错: ' + msg;
  }
  window.onerror = function (msg) { showError(String(msg)); return false; };
  function on(id, evt, fn) {
    var node = $(id);
    if (node) node.addEventListener(evt, fn);
    else showError('页面元素缺失: #' + id + '，请强制刷新页面（Ctrl+F5）');
  }
  function each(nodes, fn) {
    for (var i = 0; i < nodes.length; i++) fn(nodes[i], i);
  }
  function api(url, options) {
    return fetch(url, options).then(function (resp) {
      if (resp.status === 401) { window.location.href = '/login'; throw new Error('unauthorized'); }
      return resp.json().then(function (data) { return { ok: resp.ok, status: resp.status, data: data }; });
    }, function (err) {
      showError('请求发送失败: ' + err);
      throw err;
    });
  }
  function post(url, body) {
    return api(url, {
      method: 'POST',
      headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify(body || {})
    });
  }
  function countKeys(obj) { return Object.keys(obj).length; }

  /* ---------- tabs ---------- */
  var tabs = document.querySelectorAll('.tab');
  each(tabs, function (tab) {
    tab.addEventListener('click', function () {
      each(tabs, function (t) { t.classList.remove('active'); });
      tab.classList.add('active');
      each(['search', 'queue', 'library'], function (name) {
        $('view-' + name).hidden = name !== tab.dataset.view;
      });
      if (tab.dataset.view === 'queue') { renderCart(); stopDownloadPolling(); }
      if (tab.dataset.view === 'library') { loadLibrary(); }
      if (tab.dataset.view === 'search') { stopSearchPolling(); }
    });
  });

  /* ---------- source chips ---------- */
  var chipsBox = $('source-chips');
  var sourcesData = [];
  try {
    sourcesData = JSON.parse(chipsBox.dataset.sources || '[]');
  } catch (err) {
    showError('音源数据解析失败，请强制刷新页面（Ctrl+F5）');
  }
  each(sourcesData, function (src) {
    var chip = el('button', 'chip on', src.label);
    chip.type = 'button';
    chip.dataset.id = src.id;
    chip.addEventListener('click', function () { chip.classList.toggle('on'); });
    chipsBox.appendChild(chip);
    state.sources.push(src.id);
  });
  chipsBox.removeAttribute('data-sources');

  function selectedSources() {
    var picked = [];
    each(chipsBox.querySelectorAll('.chip.on'), function (c) { picked.push(c.dataset.id); });
    return picked;
  }

  /* ---------- search & playlist jobs (shared polling pipeline) ---------- */
  function startJob(url, body) {
    stopSearchPolling();
    $('results').textContent = '';
    $('search-empty').hidden = true;
    $('results-toolbar').hidden = true;
    $('btn-search').disabled = true;
    $('btn-playlist').disabled = true;
    $('source-status').hidden = false;
    $('source-status').textContent = '';
    state.selected = {};
    post(url, body).then(function (r) {
      if (!r.ok) {
        $('btn-search').disabled = false; $('btn-playlist').disabled = false;
        $('search-empty').textContent = r.data.error || '请求失败';
        $('search-empty').hidden = false;
        return;
      }
      state.jobId = r.data.job_id;
      state.pollTimer = setInterval(pollJob, 1500);
      pollJob();
    }).catch(function () {});
  }
  function search() {
    var keyword = $('q').value.trim();
    if (!keyword) {
      $('search-empty').textContent = '请先输入搜索关键词';
      $('search-empty').hidden = false;
      $('q').focus();
      return;
    }
    startJob('/api/search', { keyword: keyword, sources: selectedSources() });
  }
  function parsePlaylist() {
    var url = $('playlist-url').value.trim();
    if (!url) { $('playlist-url').focus(); return; }
    startJob('/api/playlist', { url: url });
  }
  function pollJob() {
    if (!state.jobId) return;
    var policy = $('quality-policy').value;
    api('/api/search/' + state.jobId + '?policy=' + policy).then(function (r) {
      if (!r.ok) { stopSearchPolling(); return; }
      renderJob(r.data);
      if (r.data.status === 'done') {
        stopSearchPolling();
        if (!r.data.items.length) { $('search-empty').hidden = false; }
      }
    }).catch(function () {});
  }
  function stopSearchPolling() {
    if (state.pollTimer) { clearInterval(state.pollTimer); state.pollTimer = null; }
    if (state.jobId) { $('btn-search').disabled = false; $('btn-playlist').disabled = false; }
  }
  function renderJob(job) {
    var status = $('source-status');
    status.textContent = '';
    each(job.sources || [], function (src) {
      var pill = el('span', 'src-pill' + (src.done ? ' done' : ''), src.label + (src.done ? ' ✓' : ' …'));
      if (src.error) { pill.classList.add('fail'); pill.textContent = src.label + ' 失败'; pill.title = src.error; }
      status.appendChild(pill);
    });
    state.items = job.items || [];
    var visible = {};
    each(state.items, function (it) { visible[it.key] = true; });
    var kept = {};
    each(Object.keys(state.selected), function (k) { if (visible[k]) kept[k] = true; });
    state.selected = kept;
    var results = $('results');
    results.textContent = '';
    each(state.items, function (item) { results.appendChild(renderResultRow(item, job.id)); });
    var hasItems = state.items.length > 0;
    $('results-toolbar').hidden = !hasItems;
    $('result-count').textContent = '共 ' + state.items.length + ' 首';
    syncSelectionUi();
  }
  function renderResultRow(item, jobId) {
    var row = el('div', 'row');
    var cb = el('input', 'cb');
    cb.type = 'checkbox';
    cb.checked = !!state.selected[item.key];
    cb.addEventListener('change', function () {
      if (cb.checked) state.selected[item.key] = true;
      else delete state.selected[item.key];
      syncSelectionUi();
    });
    row.appendChild(cb);
    var main = el('div', 'row-main');
    main.appendChild(el('div', 'row-title', item.song_name));
    var sub = el('div', 'row-sub', item.singers + (item.album ? ' · ' + item.album : ''));
    main.appendChild(sub);
    row.appendChild(main);
    var side = el('div', 'row-side');
    var q = el('span', 'q ' + (item.fake ? 'fake' : item.level), item.fake ? 'FAKE!' : item.quality);
    side.appendChild(q);
    if (item.is_best) { side.appendChild(el('span', 'q best', '最优')); }
    side.appendChild(el('span', 'tag source', item.source_label));
    if (item.file_size || item.duration) {
      side.appendChild(el('span', 'meta', [item.file_size, item.duration].filter(Boolean).join(' · ')));
    }
    var btn = el('button', 'btn btn-primary btn-mini', '+ 队列');
    btn.addEventListener('click', function () {
      addToCart(jobId, [item.key], btn);
    });
    side.appendChild(btn);
    row.appendChild(side);
    return row;
  }
  function syncSelectionUi() {
    $('sel-count').textContent = countKeys(state.selected);
    var all = state.items.length > 0 && countKeys(state.selected) === state.items.length;
    $('select-all').checked = all;
    $('cart-sel-count').textContent = countKeys(state.cartSelected);
  }
  function addToCart(jobId, keys, btn) {
    if (btn) btn.disabled = true;
    post('/api/cart/add', { job_id: jobId, keys: keys, best: $('auto-best').checked }).then(function (r) {
      if (r.ok) updateCartBadge(r.data.count);
      if (btn) {
        btn.disabled = false;
        if (r.ok) { btn.textContent = '已加入'; setTimeout(function () { btn.textContent = '+ 队列'; }, 1200); }
      }
    }).catch(function () { if (btn) btn.disabled = false; });
  }

  /* ---------- batch add / batch remove ---------- */
  on('select-all', 'change', function () {
    var box = $('select-all');
    var onAll = box.checked;
    state.selected = {};
    if (onAll) each(state.items, function (it) { state.selected[it.key] = true; });
    each($('results').querySelectorAll('.cb'), function (cb) { cb.checked = onAll; });
    syncSelectionUi();
  });
  on('btn-add-selected', 'click', function () {
    var keys = Object.keys(state.selected);
    if (!keys.length || !state.jobId) return;
    addToCart(state.jobId, keys, null);
    state.selected = {};
    each($('results').querySelectorAll('.cb'), function (cb) { cb.checked = false; });
    syncSelectionUi();
  });
  on('btn-add-all', 'click', function () {
    if (!state.items.length || !state.jobId) return;
    var keys = [];
    each(state.items, function (it) { keys.push(it.key); });
    addToCart(state.jobId, keys, null);
    state.selected = {};
    each($('results').querySelectorAll('.cb'), function (cb) { cb.checked = false; });
    syncSelectionUi();
  });

  /* ---------- cart ---------- */
  function updateCartBadge(count) {
    var badge = $('cart-badge');
    badge.hidden = !count;
    badge.textContent = count;
  }
  function renderCart() {
    api('/api/cart').then(function (r) {
      if (!r.ok) return;
      updateCartBadge(r.data.count);
      state.cartSelected = {};
      var list = $('cart-list');
      list.textContent = '';
      $('cart-empty').hidden = r.data.count > 0;
      $('cart-toolbar').hidden = r.data.count === 0;
      each(r.data.items || [], function (item) { list.appendChild(renderCartRow(item)); });
      syncSelectionUi();
    }).catch(function () {});
  }
  function renderCartRow(item) {
    var row = el('div', 'row');
    var cb = el('input', 'cb');
    cb.type = 'checkbox';
    cb.dataset.idx = item.idx;
    cb.addEventListener('change', function () {
      if (cb.checked) state.cartSelected[item.idx] = true;
      else delete state.cartSelected[item.idx];
      syncSelectionUi();
    });
    row.appendChild(cb);
    var main = el('div', 'row-main');
    main.appendChild(el('div', 'row-title', item.song_name));
    main.appendChild(el('div', 'row-sub', item.singers));
    row.appendChild(main);
    var side = el('div', 'row-side');
    side.appendChild(el('span', 'q ' + (item.fake ? 'fake' : ''), item.fake ? 'FAKE!' : item.quality));
    side.appendChild(el('span', 'tag source', item.source_label));
    var btn = el('button', 'btn btn-ghost btn-mini', '移除');
    btn.addEventListener('click', function () {
      post('/api/cart/remove', { indices: [item.idx] }).then(function () { renderCart(); }).catch(function () {});
    });
    side.appendChild(btn);
    row.appendChild(side);
    return row;
  }
  on('cart-select-all', 'change', function () {
    var box = $('cart-select-all');
    var onAll = box.checked;
    state.cartSelected = {};
    var boxes = $('cart-list').querySelectorAll('.cb');
    if (onAll) each(boxes, function (cb) { state.cartSelected[cb.dataset.idx] = true; });
    each(boxes, function (cb) { cb.checked = onAll; });
    syncSelectionUi();
  });
  on('btn-remove-selected', 'click', function () {
    var indices = Object.keys(state.cartSelected);
    if (!indices.length) return;
    var nums = [];
    each(indices, function (i) { nums.push(Number(i)); });
    post('/api/cart/remove', { indices: nums }).then(function () { renderCart(); }).catch(function () {});
  });

  /* ---------- download ---------- */
  function downloadAll() {
    var btn = $('btn-download-all');
    btn.disabled = true;
    post('/api/cart/download', {}).then(function (r) {
      btn.disabled = false;
      if (!r.ok) { return; }
      startDownloadPolling(r.data.job_id);
    }).catch(function () { btn.disabled = false; });
  }
  function startDownloadPolling(jobId) {
    stopDownloadPolling();
    $('dl-progress').hidden = false;
    state.dlTimer = setInterval(function () {
      api('/api/download/' + jobId).then(function (r) {
        if (!r.ok) { stopDownloadPolling(); return; }
        renderDownload(r.data);
        if (r.data.status === 'done' || r.data.status === 'error') {
          stopDownloadPolling();
          renderCart();
        }
      }).catch(function () {});
    }, 1000);
  }
  function stopDownloadPolling() {
    if (state.dlTimer) { clearInterval(state.dlTimer); state.dlTimer = null; }
  }
  function renderDownload(job) {
    var box = $('dl-progress');
    var pct = job.total ? Math.round(100 * job.processed / job.total) : 0;
    box.textContent = '';
    box.appendChild(el('div', '', '下载中 ' + job.processed + '/' + job.total + '（成功 ' + job.files.length + ' 个）' + (job.status === 'done' ? ' · 完成' : '')));
    var barWrap = el('div', 'bar');
    var bar = el('div', '');
    bar.style.width = pct + '%';
    barWrap.appendChild(bar);
    box.appendChild(barWrap);
    if (job.files.length) {
      box.appendChild(el('div', 'files', job.files.map(function (f) { return f.name + '（' + f.size_mb + 'MB）'; }).join('、')));
    }
    if (job.errors.length) {
      box.appendChild(el('div', 'errs', job.errors.join('；')));
    }
  }

  /* ---------- library ---------- */
  function loadLibrary() {
    api('/api/library').then(function (r) {
      if (!r.ok) return;
      var list = $('library-list');
      list.textContent = '';
      $('library-empty').hidden = r.data.files.length > 0;
      each(r.data.files || [], function (file) {
        var row = el('div', 'row');
        var main = el('div', 'row-main');
        main.appendChild(el('div', 'row-title', file.name));
        main.appendChild(el('div', 'row-sub', file.size_mb + 'MB'));
        row.appendChild(main);
        var side = el('div', 'row-side');
        var play = el('button', 'btn btn-primary btn-mini', '▶ 播放');
        play.addEventListener('click', function () {
          var player = $('player');
          player.hidden = false;
          player.src = '/file/' + file.rel.split('/').map(encodeURIComponent).join('/');
          player.play();
        });
        side.appendChild(play);
        var dl = el('a', 'btn btn-ghost btn-mini', '下载');
        dl.href = '/file/' + file.rel.split('/').map(encodeURIComponent).join('/') + '?dl=1';
        side.appendChild(dl);
        row.appendChild(side);
        list.appendChild(row);
      });
    }).catch(function () {});
  }

  /* ---------- wire up ---------- */
  on('btn-search', 'click', search);
  on('q', 'keydown', function (e) { if (e.key === 'Enter') search(); });
  on('btn-playlist', 'click', parsePlaylist);
  on('playlist-url', 'keydown', function (e) { if (e.key === 'Enter') parsePlaylist(); });
  on('quality-policy', 'change', function () { if (state.jobId) pollJob(); });
  on('btn-download-all', 'click', downloadAll);
  on('btn-clear-cart', 'click', function () {
    post('/api/cart/clear', {}).then(function () { renderCart(); }).catch(function () {});
  });
  on('btn-refresh-library', 'click', loadLibrary);
  api('/api/cart').then(function (r) { if (r.ok) updateCartBadge(r.data.count); }).catch(function () {});
})();
