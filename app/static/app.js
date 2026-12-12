// Interfejs (moduł 5a): motyw jasny/ciemny, menu chowane, „pokaż hasło”, data i godzina.
// Ładowany w <head> bez defer – motyw ustawiany przed narysowaniem strony (bez mignięcia).
(() => {
  const root = document.documentElement;
  const THEME_KEY = "ksc-theme";
  const MENU_KEY = "ksc-menu-closed";
  const systemDark = matchMedia("(prefers-color-scheme: dark)");
  const saved = localStorage.getItem(THEME_KEY);
  root.dataset.theme = saved || (systemDark.matches ? "dark" : "light");
  root.classList.remove("no-js"); // bez skryptu menu na telefonie jest zwykłą listą

  const EYE =
    '<svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" ' +
    'stroke-width="2" aria-hidden="true"><path d="M2 12s3.5-7 10-7 10 7 10 7-3.5 7-10 7S2 12 2 12z"/>' +
    '<circle cx="12" cy="12" r="3"/></svg>';

  function setupTheme() {
    for (const button of document.querySelectorAll(".theme-toggle")) {
      const label = () =>
        (button.textContent = root.dataset.theme === "dark" ? "Przełącz na jasny" : "Przełącz na ciemny");
      label();
      button.addEventListener("click", () => {
        root.dataset.theme = root.dataset.theme === "dark" ? "light" : "dark";
        localStorage.setItem(THEME_KEY, root.dataset.theme);
        label();
      });
    }
  }

  function setupMenu() {
    const shell = document.querySelector(".shell");
    const button = document.getElementById("menu-toggle");
    if (!shell || !button) return;
    const mobile = matchMedia("(max-width: 760px)");
    if (!mobile.matches && localStorage.getItem(MENU_KEY) === "1") shell.classList.add("menu-closed");
    const menu = document.getElementById("menu");
    const sync = () => {
      const open = mobile.matches
        ? shell.classList.contains("menu-open")
        : !shell.classList.contains("menu-closed");
      button.setAttribute("aria-expanded", String(open));
      menu.inert = !open; // schowane menu poza kolejnością Tab i czytnikiem
    };
    const closeMobile = () => {
      if (!mobile.matches || !shell.classList.contains("menu-open")) return false;
      shell.classList.remove("menu-open");
      sync();
      return true;
    };
    button.addEventListener("click", () => {
      if (mobile.matches) {
        shell.classList.toggle("menu-open");
      } else {
        const closed = shell.classList.toggle("menu-closed");
        localStorage.setItem(MENU_KEY, closed ? "1" : "0");
      }
      sync();
    });
    // Esc i stuknięcie poza menu zamykają je na telefonie; fokus wraca na przycisk
    document.addEventListener("keydown", (event) => {
      if (event.key === "Escape" && closeMobile()) button.focus();
    });
    document.addEventListener("click", (event) => {
      if (!menu.contains(event.target) && !button.contains(event.target)) closeMobile();
    });
    mobile.addEventListener("change", sync);
    sync();
  }

  // decyzja autora: hasło domyślnie ukryte, przycisk „oko” pokazuje je na żądanie
  function setupReveal() {
    for (const input of document.querySelectorAll('input[type="password"]')) {
      const box = document.createElement("div");
      box.className = "reveal";
      input.replaceWith(box);
      const button = document.createElement("button");
      button.type = "button";
      button.innerHTML = EYE;
      button.setAttribute("aria-label", "Pokaż hasło");
      button.setAttribute("aria-pressed", "false");
      button.addEventListener("click", () => {
        const show = input.type === "password";
        input.type = show ? "text" : "password";
        button.setAttribute("aria-pressed", String(show));
        button.setAttribute("aria-label", show ? "Ukryj hasło" : "Pokaż hasło");
        input.focus();
      });
      box.append(input, button);
    }
    // przy wysyłce formularza hasło znowu ukryte (nie zostaje odsłonięte po błędzie)
    document.addEventListener("submit", (event) => {
      for (const input of event.target.querySelectorAll(".reveal input")) input.type = "password";
    });
  }

  function setupClock() {
    const clock = document.getElementById("clock");
    if (!clock) return;
    const format = new Intl.DateTimeFormat("pl-PL", {
      timeZone: "Europe/Warsaw",
      weekday: "long",
      day: "numeric",
      month: "long",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
    });
    const tick = () => (clock.textContent = format.format(new Date()));
    tick();
    setInterval(tick, 15000);
  }

  // Dymek (i) liczony względem okna (position: fixed): tabela z przewijaniem go nie przytnie,
  // a przy krawędzi ekranu dosuwa się do środka albo otwiera pod ikonką.
  // Bez skryptu dymek zostaje w zwykłym miejscu nad ikonką.
  function placeTip(info) {
    const tip = info.querySelector(".info-tip");
    const button = info.querySelector(".info-btn");
    if (!tip || !button || getComputedStyle(tip).display === "none") return;
    const gap = 8;
    tip.style.position = "fixed";
    const b = button.getBoundingClientRect();
    const t = tip.getBoundingClientRect();
    const left = Math.min(Math.max(gap, b.left - gap), innerWidth - t.width - gap);
    const above = b.top - t.height - gap;
    tip.style.left = `${Math.max(gap, left)}px`;
    tip.style.top = `${above >= gap ? above : b.bottom + gap}px`;
    tip.style.bottom = "auto";
  }
  const openTip = () => document.querySelector(".info:hover, .info:focus-within");
  for (const type of ["mouseover", "focusin"]) {
    document.addEventListener(type, (event) => {
      const info = event.target.closest?.(".info");
      if (info) placeTip(info);
    });
  }
  document.addEventListener("scroll", () => openTip() && placeTip(openTip()), {
    capture: true,
    passive: true,
  });

  // Esc chowa wyjaśnienie (i) – zdejmuje fokus z ikonki (WCAG 1.4.13: treść da się zamknąć)
  document.addEventListener("keydown", (event) => {
    if (event.key === "Escape" && document.activeElement?.classList.contains("info-btn")) {
      document.activeElement.blur();
    }
  });

  // widok do druku: przycisk „Drukuj / zapisz jako PDF” (bez skryptów w HTML – CSP)
  document.addEventListener("click", (event) => {
    if (event.target.closest("[data-print]")) window.print();
  });

  // pole zależne (np. „które państwa” po „tak”) widoczne tylko przy tej odpowiedzi;
  // bez skryptu pole zostaje widoczne, a serwer i tak czyści je przy innej odpowiedzi
  function setupShowIf() {
    for (const section of document.querySelectorAll("[data-show-if]")) {
      const [name, value] = section.dataset.showIf.split("=");
      const form = section.closest("form");
      const sync = () => (section.hidden = form.elements[name]?.value !== value);
      form.addEventListener("change", sync);
      sync();
    }
  }

  // formularz treści raportu pamięta niezapisane zmiany – napis przy „Zapisz treść”,
  // przycisk przekazania czeka na zapis, przeglądarka pyta przed opuszczeniem strony
  function setupDirtyGuard() {
    const form = document.querySelector("form[data-dirty-guard]");
    if (!form) return;
    const notes = document.querySelectorAll(".dirty-note");
    const submitButton = document.querySelector(".submit-box button[type=submit]");
    const sync = () => {
      const dirty = form.dataset.dirty === "1";
      for (const note of notes) note.hidden = !dirty;
      if (submitButton) submitButton.disabled = dirty;
    };
    form.addEventListener("input", () => {
      form.dataset.dirty = "1";
      sync();
    });
    form.addEventListener("saved", sync);
    form.addEventListener("submit", () => {
      form.dataset.dirty = "";
    });
    window.addEventListener("beforeunload", (event) => {
      if (form.dataset.dirty === "1") event.preventDefault();
    });
    sync(); // po nieudanym zapisie strona przychodzi już z niezapisaną treścią
  }

  // pod momentem wykrycia na żywo terminy 24 h i 72 h (gdy incydent okaże się poważny)
  function setupDeadlinePreview() {
    const format = new Intl.DateTimeFormat("pl-PL", {
      day: "2-digit", month: "2-digit", year: "numeric", hour: "2-digit", minute: "2-digit",
    });
    for (const out of document.querySelectorAll("[data-deadlines-for]")) {
      const input = document.getElementById(out.dataset.deadlinesFor);
      const sync = () => {
        const start = new Date(input.value); // datetime-local = czas lokalny przeglądarki
        if (Number.isNaN(start.getTime())) return (out.textContent = "");
        const after = (hours) => format.format(new Date(start.getTime() + hours * 3_600_000));
        out.textContent = `: 24 h – do ${after(24)}, 72 h – do ${after(72)}`;
      };
      input.addEventListener("input", sync);
      sync();
    }
  }

  // filtr listy (opiekun) działa od razu po wyborze; „Szukaj” zostaje dla pola tekstowego
  function setupAutosubmit() {
    for (const form of document.querySelectorAll("form[data-autosubmit]")) {
      form.addEventListener("change", (event) => {
        if (event.target.matches("select, input[type=checkbox]")) form.requestSubmit();
      });
    }
  }

  // zakładki przewijane w bok – zanikająca krawędź mówi, że jest ich więcej
  function setupScrollHints() {
    for (const bar of document.querySelectorAll(".tabs")) {
      const sync = () => {
        bar.classList.toggle("has-more", bar.scrollLeft + bar.clientWidth < bar.scrollWidth - 1);
      };
      bar.addEventListener("scroll", sync, { passive: true });
      addEventListener("resize", sync);
      sync();
    }
  }

  // na telefonie filtry listy zwinięte, jeśli żaden nie jest ustawiony
  function setupFilterBox() {
    const box = document.querySelector("details.filters-box");
    if (box && matchMedia("(max-width: 760px)").matches && !box.dataset.active) box.open = false;
  }

  // pole widoczne tylko gdy wskazane pole różni się od zapisanej wartości
  function setupShowIfChanged() {
    for (const box of document.querySelectorAll("[data-show-if-changed]")) {
      const input = document.getElementById(box.dataset.showIfChanged);
      const textarea = box.querySelector("textarea");
      const sync = () => {
        box.hidden = input.value === box.dataset.original && !textarea?.value;
      };
      input.addEventListener("input", sync);
      sync();
    }
  }

  document.addEventListener("DOMContentLoaded", () => {
    setupTheme();
    setupDirtyGuard();
    setupDeadlinePreview();
    setupAutosubmit();
    setupScrollHints();
    setupFilterBox();
    setupShowIfChanged();
    setupShowIf();
    setupMenu();
    setupReveal();
    setupClock();
  });
})();
