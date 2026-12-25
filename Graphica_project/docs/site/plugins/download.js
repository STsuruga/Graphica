// プラグインのダウンロードのボタン。
// zip の名前には版の番号が入るので、押したときに GitHub の最新のリリースから zip の URL を読む。
// 読めないとき・JavaScript が切れているときは、href の releases/latest のページに進む(古い版は落とさない)。
//   <a data-plugin="nmr" href=".../releases/latest">       ボタン。data-eager を付けると、開いたときに読んでおく
//   <p data-plugin-meta="nmr"></p>                         版・公開日・大きさを出す所
(function () {
  'use strict';
  var KEEP_MS = 60 * 60 * 1000;  // API は同じ回線から1時間に60回までなので、結果を1時間使い回す
  var TIMEOUT_MS = 10000;
  var waiting = {};

  function repo(name) { return 'https://github.com/STsuruga/graphica-plugin-' + name; }

  function isZipUrl(name, url) {
    var base = repo(name) + '/releases/download/';
    return typeof url === 'string' && url.indexOf(base) === 0 &&
      /^[\w.+-]+\/[\w.+-]+\.zip$/.test(url.slice(base.length)) && url.indexOf('..') < 0;
  }

  function kept(name) {
    try {
      var info = JSON.parse(localStorage.getItem('graphica-plugin-' + name));
      var age = Date.now() - info.at;
      return age >= 0 && age < KEEP_MS && isZipUrl(name, info.url) ? info : null;
    } catch (e) { return null; }
  }

  function keep(name, info) {
    try { localStorage.setItem('graphica-plugin-' + name, JSON.stringify(info)); } catch (e) { /* 控えられなくても動く */ }
  }

  function latest(name) {
    var info = kept(name);
    if (info) return Promise.resolve(info);
    if (waiting[name]) return waiting[name];
    var stop = new AbortController();
    var timer = setTimeout(function () { stop.abort(); }, TIMEOUT_MS);
    waiting[name] = fetch('https://api.github.com/repos/STsuruga/graphica-plugin-' + name + '/releases/latest', { signal: stop.signal })
      .then(function (r) {
        if (!r.ok) throw new Error('HTTP ' + r.status);
        return r.json();
      })
      .then(function (release) {
        var zip = (release.assets || []).filter(function (a) { return /\.zip$/.test(a.name); })[0];
        if (!zip || !isZipUrl(name, zip.browser_download_url)) throw new Error('zip が見つかりません');
        var found = {
          at: Date.now(), url: zip.browser_download_url, file: zip.name, version: release.tag_name,
          date: (release.published_at || '').slice(0, 10).replace(/-/g, '/'), size: zip.size
        };
        keep(name, found);
        return found;
      })
      .finally(function () { clearTimeout(timer); delete waiting[name]; });
    return waiting[name];
  }

  function say(name, text) {
    document.querySelectorAll('[data-plugin-meta="' + name + '"]').forEach(function (el) { el.textContent = text; });
  }

  function describe(info) {
    var size = info.size ? Math.max(1, Math.round(info.size / 1024)) + ' KB' : '';
    return ['最新版 ' + info.version, info.date ? info.date + ' 公開' : '', size].filter(Boolean).join(' · ');
  }

  document.querySelectorAll('a[data-plugin]').forEach(function (button) {
    var name = button.getAttribute('data-plugin');
    var page = button.href;

    button.addEventListener('click', function (event) {
      // 新しいタブで開く操作は、リンクのまま(リリースのページ)にする
      if (event.button !== 0 || event.ctrlKey || event.metaKey || event.shiftKey || event.altKey) return;
      event.preventDefault();
      if (button.getAttribute('aria-busy') === 'true') return;
      button.setAttribute('aria-busy', 'true');
      if (!kept(name)) say(name, '最新版を調べています…');
      latest(name).then(function (info) {
        say(name, describe(info) + ' · ダウンロードを始めました');
        location.href = info.url;
      }, function () {
        say(name, '最新版を調べられなかったので、リリースのページを開きます。');
        location.href = page;
      }).then(function () { button.removeAttribute('aria-busy'); });
    });

    if (button.hasAttribute('data-eager')) {
      latest(name).then(function (info) {
        if (button.getAttribute('aria-busy') !== 'true') say(name, describe(info));
      }, function () {
        if (button.getAttribute('aria-busy') !== 'true') say(name, '最新版の番号を調べられませんでした。ボタンを押すと、もう一度調べます。');
      });
    }
  });
})();
