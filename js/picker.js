/* Table and the City – homepage chooser: step 1 country, step 2 city → guide.html?country=&city=.
   Lists only countries with at least one active city, and only active cities (data/cities.json). Always starts at the country step (also with one country); Back and the browser back button return to it.
   Remembers the last city (tatc.lastCity, same key the guide used before) and marks it as selected. Texts are translated by js/i18n.js. */
(function () {
  'use strict';
  var KEY = 'tatc.lastCity', last = null;
  try { last = localStorage.getItem(KEY); } catch (e) {}
  var $ = function (s) { return document.querySelector(s); };
  var esc = function (s) { return String(s).replace(/[&<>"]/g, function (c) { return { '&': '&amp;', '<': '&lt;', '>': '&gt;', '"': '&quot;' }[c]; }); };
  var list = $('#cp-list'), title = $('#cp-title'), back = $('#cp-back'), countries = [];
  var url = function (co, c) { return 'guide.html?country=' + encodeURIComponent(co) + '&city=' + encodeURIComponent(c); };
  function showCountries() {
    title.textContent = 'Choose a country'; back.hidden = true;
    list.innerHTML = countries.map(function (co, i) { return '<li><button class="cp-opt" type="button" data-co="' + i + '">' + esc(co.name) + '<span class="cp-n">' + co.act.length + '</span></button></li>'; }).join('');
  }
  function showCities(i, push) {
    var co = countries[i]; if (!co) { showCountries(); return; }
    if (push) { try { history.pushState({ cp: i }, ''); } catch (e) {} }
    title.textContent = 'Choose your city'; back.hidden = false;
    list.innerHTML = co.act.map(function (c) { return '<li><a class="cp-opt' + (c.id === last ? ' is-sel' : '') + '" href="' + url(co.id, c.id) + '" data-city="' + esc(c.id) + '">' + esc(c.name) + '</a></li>'; }).join('');
    var sel = list.querySelector('.is-sel') || list.querySelector('a'); if (sel) sel.focus();
  }
  function focusFirst() { var f = list.querySelector('button'); if (f) f.focus(); }
  window.addEventListener('popstate', function (e) {
    if (!countries.length) return;
    if (e.state && e.state.cp != null) showCities(e.state.cp); else { showCountries(); focusFirst(); }
  });
  list.addEventListener('click', function (e) {
    var b = e.target.closest('[data-co]'); if (b) { showCities(+b.dataset.co, true); return; }
    var a = e.target.closest('[data-city]'); if (a) { try { localStorage.setItem(KEY, a.dataset.city); } catch (x) {} }
  });
  back.addEventListener('click', function () { showCountries(); focusFirst(); if (history.state && history.state.cp != null) { try { history.replaceState(null, ''); } catch (e) {} } });
  fetch('data/cities.json').then(function (r) { return r.json(); }).then(function (cfg) {
    countries = (cfg.countries || []).map(function (co) {
      return { id: String(co.code).toLowerCase(), name: co.name, act: (co.cities || []).filter(function (c) { return c.active; }).map(function (c) { return { id: c.id, name: c.nameEn || c.name }; }) };
    }).filter(function (co) { return co.act.length; });
    if (!countries.length) return;
    var st = history.state; if (st && st.cp != null && countries[st.cp]) showCities(st.cp); else showCountries();
  }).catch(function () { /* keep the static fallback list */ });
})();
