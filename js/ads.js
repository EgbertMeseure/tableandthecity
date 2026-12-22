/* AdSense slots (max 2 on the whole site, see js/config.js). Off = no script, no cookies, slots stay hidden.
   On = loads adsbygoogle.js once (which also brings Google's certified consent message from Privacy & messaging), fills each
   .adslot[data-slot] with its ad unit, and hides a slot again when Google reports data-ad-status="unfilled". No auto/anchor/vignette ads. */
(function () {
  var C = window.TG_CONFIG || {}, ID = C.ADSENSE_CLIENT || '', S = C.ADSENSE_SLOTS || {};
  var ON = !!ID && Object.keys(S).some(function (k) { return !!S[k]; });
  function init() {
    document.querySelectorAll('[data-ads-only]').forEach(function (e) { e.hidden = !ON; });
    document.querySelectorAll('[data-ads-off]').forEach(function (e) { e.hidden = ON; });
    if (!ON) return;
    var slots = Array.prototype.filter.call(document.querySelectorAll('.adslot[data-slot]'), function (e) { return !!S[e.dataset.slot]; });
    if (!slots.length && !document.querySelector('[data-consent-link]')) return;
    window.googlefc = window.googlefc || {}; window.googlefc.callbackQueue = window.googlefc.callbackQueue || [];
    window.googlefc.callbackQueue.push({ CONSENT_API_READY: function () {
      document.querySelectorAll('[data-consent-link]').forEach(function (b) { b.hidden = false; b.onclick = function (ev) { ev.preventDefault(); window.googlefc.showRevocationMessage(); }; });
    } });
    var s = document.createElement('script'); s.async = true; s.crossOrigin = 'anonymous';
    s.src = 'https://pagead2.googlesyndication.com/pagead/js/adsbygoogle.js?client=' + encodeURIComponent(ID);
    document.head.appendChild(s);
    slots.forEach(function (box) {
      var ins = document.createElement('ins'); ins.className = 'adsbygoogle'; ins.style.display = 'block';
      ins.setAttribute('data-ad-client', ID); ins.setAttribute('data-ad-slot', S[box.dataset.slot]);
      ins.setAttribute('data-ad-format', 'auto'); ins.setAttribute('data-full-width-responsive', 'true');
      box.appendChild(ins); box.hidden = false;
      new MutationObserver(function () { if (ins.getAttribute('data-ad-status') === 'unfilled') box.hidden = true; }).observe(ins, { attributes: true, attributeFilter: ['data-ad-status'] });
      try { (window.adsbygoogle = window.adsbygoogle || []).push({}); } catch (_) {}
    });
  }
  if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', init); else init();
})();
