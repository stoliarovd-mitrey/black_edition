/* Навигация и экспорт презентации «Королевский подарок».
   Без внешних зависимостей: PDF делается через печать браузера, макет задаёт @media print в presentation.css. */
(function () {
  'use strict';

  var deck = document.getElementById('deck');
  var slides = Array.prototype.slice.call(deck.querySelectorAll('.slide'));
  var counter = document.getElementById('counter');
  var bar = document.getElementById('bar');
  var prevBtn = document.getElementById('prev');
  var nextBtn = document.getElementById('next');
  var fsBtn = document.getElementById('fs');
  var pdfBtn = document.getElementById('pdf');

  var SLIDE_W = 1080;
  var SLIDE_H = 1440;
  var current = 0;

  function clamp(n) {
    return Math.max(0, Math.min(slides.length - 1, n));
  }

  function fit() {
    // Подгоняем холст 1080x1440 под окно, оставляя место под панель управления.
    var availH = window.innerHeight - 108;
    var availW = window.innerWidth - 40;
    var scale = Math.min(availW / SLIDE_W, availH / SLIDE_H);
    deck.style.setProperty('--scale', String(Math.max(0.2, scale)));
  }

  function show(n, updateHash) {
    current = clamp(n);
    slides.forEach(function (slide, i) {
      slide.classList.toggle('is-active', i === current);
    });
    counter.textContent = (current + 1) + ' / ' + slides.length;
    bar.style.width = ((current + 1) / slides.length * 100) + '%';
    prevBtn.disabled = current === 0;
    nextBtn.disabled = current === slides.length - 1;
    if (updateHash !== false) {
      history.replaceState(null, '', '#' + slides[current].id);
    }
    slides[current].scrollIntoView({ block: 'nearest' });
  }

  function indexOfHash() {
    var id = location.hash.replace('#', '');
    var found = slides.filter(function (s) { return s.id === id; })[0];
    return found ? slides.indexOf(found) : 0;
  }

  prevBtn.addEventListener('click', function () { show(current - 1); });
  nextBtn.addEventListener('click', function () { show(current + 1); });

  document.addEventListener('keydown', function (e) {
    if (e.ctrlKey || e.metaKey || e.altKey) {
      if (e.key === 'p' || e.key === 'P') return; // отдаём браузерную печать
      return;
    }
    switch (e.key) {
      case 'ArrowRight':
      case 'PageDown':
      case ' ':
      case 'Spacebar':
        // пробел листает только вне ссылок и полей
        e.preventDefault();
        show(current + 1);
        break;
      case 'ArrowLeft':
      case 'PageUp':
        e.preventDefault();
        show(current - 1);
        break;
      case 'Home':
        e.preventDefault();
        show(0);
        break;
      case 'End':
        e.preventDefault();
        show(slides.length - 1);
        break;
      case 'f':
      case 'F':
        toggleFullscreen();
        break;
    }
  });

  // Сенсорные свайпы
  var touchX = null;
  deck.addEventListener('touchstart', function (e) {
    touchX = e.changedTouches[0].clientX;
  }, { passive: true });

  deck.addEventListener('touchend', function (e) {
    if (touchX === null) return;
    var dx = e.changedTouches[0].clientX - touchX;
    touchX = null;
    if (Math.abs(dx) < 60) return;
    show(dx < 0 ? current + 1 : current - 1);
  }, { passive: true });

  function toggleFullscreen() {
    if (!document.fullscreenElement) {
      document.documentElement.requestFullscreen().catch(function () {});
    } else {
      document.exitFullscreen().catch(function () {});
    }
  }

  document.addEventListener('fullscreenchange', function () {
    fsBtn.textContent = document.fullscreenElement ? 'Выйти из экрана' : 'Во весь экран';
    fit();
  });

  pdfBtn.addEventListener('click', function () {
    // Печать в PDF: все слайды становятся страницами 3:4 через @media print.
    window.print();
  });

  window.addEventListener('resize', fit);
  window.addEventListener('hashchange', function () { show(indexOfHash(), false); });

  fit();
  show(indexOfHash(), false);
})();
