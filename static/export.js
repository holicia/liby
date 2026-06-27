// liby 내보내기: fetch→클립보드 복사 + 토스트 + 모드 토글
function showToast(msg) {
  let t = document.getElementById('liby-toast');
  if (!t) {
    t = document.createElement('div');
    t.id = 'liby-toast';
    t.style.cssText =
      'position:fixed;left:50%;bottom:24px;transform:translateX(-50%);' +
      'background:#15181c;color:#eef0f2;border:1px solid #262b31;padding:10px 16px;' +
      'border-radius:10px;font-size:13px;z-index:9999;box-shadow:0 4px 16px rgba(0,0,0,.3);' +
      'transition:opacity .3s;max-width:90vw;text-align:center;';
    document.body.appendChild(t);
  }
  t.textContent = msg;
  t.style.opacity = '1';
  clearTimeout(t._timer);
  t._timer = setTimeout(function () { t.style.opacity = '0'; }, 2600);
}

async function copyExport(url, warnChars) {
  try {
    const resp = await fetch(url);
    if (!resp.ok) { showToast('내보내기 실패: ' + resp.status); return; }
    const text = await resp.text();
    let copied = false;
    try {
      await navigator.clipboard.writeText(text);
      copied = true;
    } catch (e) {
      const ta = document.createElement('textarea');
      ta.value = text; ta.style.position = 'fixed'; ta.style.opacity = '0';
      document.body.appendChild(ta); ta.focus(); ta.select();
      try { copied = document.execCommand('copy'); } catch (e2) { copied = false; }
      document.body.removeChild(ta);
    }
    if (!copied) { showToast('복사 실패 — 파일 다운로드를 이용하세요'); return; }
    const n = text.length.toLocaleString();
    if (warnChars && text.length > warnChars) {
      showToast('복사됨 (' + n + '자) — 용량이 큽니다. 파일 저장을 권장합니다');
    } else {
      showToast('복사됨 (' + n + '자)');
    }
  } catch (e) {
    showToast('내보내기 오류: ' + e.message);
  }
}

function setExportMode(barId, mode) {
  const bar = document.getElementById(barId);
  if (!bar) return;
  bar.dataset.mode = mode;
  bar.querySelectorAll('[data-m]').forEach(function (b) {
    const on = b.dataset.m === mode;
    b.classList.toggle('bg-brand-tint', on);
    b.classList.toggle('text-brand', on);
    b.classList.toggle('font-semibold', on);
    b.classList.toggle('text-muted', !on);
  });
}

function _exportUrl(barId, base, download) {
  const bar = document.getElementById(barId);
  const mode = (bar && bar.dataset.mode) || 'insight';
  return base + '?mode=' + mode + '&download=' + download;
}

function copyExportFromBar(barId, base) {
  copyExport(_exportUrl(barId, base, 0), window.EXPORT_WARN_CHARS || 40000);
}

function downloadExportFromBar(barId, base) {
  window.location = _exportUrl(barId, base, 1);
}
