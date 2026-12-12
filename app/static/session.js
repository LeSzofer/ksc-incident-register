// Sesja „1 h + 5 min” (decyzja autora, DECYZJE-MODUL4.md): po 1 h bez działania okno
// „Czy nadal pracujesz?” z odliczaniem 5 min. „Tak” przedłuża sesję, brak reakcji – strona
// logowania. Serwer i tak unieważnia sesję po 65 min; ten skrypt tylko o tym uprzedza.
// Pisanie w formularzu też jest działaniem: przedłuża sesję (żądanie najwyżej co 5 min),
// żeby długi raport nie przepadł przy wylogowaniu.
// shortcut: licznik każdej karty osobno – aktywność w innej karcie nie zatrzymuje okna tutaj.
(() => {
  const body = document.body;
  const idleMs = Number(body.dataset.sessionIdle) * 1000;
  const confirmMs = Number(body.dataset.sessionConfirm) * 1000;
  const dialog = document.getElementById("session-dialog");
  const countdown = document.getElementById("session-countdown");
  if (!dialog || !countdown) return; // widok do druku nie ma okna sesji (F29)
  const pingEveryMs = 5 * 60 * 1000;
  let warnTimer, tickTimer, deadline;
  let lastPing = Date.now(); // wejście na stronę samo odświeżyło sesję

  const csrfHeaders = { "X-CSRF-Token": body.dataset.csrf };
  // brak reakcji = wylogowanie na serwerze (nie tylko przejście na stronę logowania)
  async function expired() {
    clearInterval(tickTimer);
    try {
      await fetch("/logout", { method: "POST", headers: csrfHeaders });
    } finally {
      location.assign("/login?wygasla=1");
    }
  }
  const format = (ms) => {
    const s = Math.max(0, Math.ceil(ms / 1000));
    return `${Math.floor(s / 60)}:${String(s % 60).padStart(2, "0")}`;
  };

  function tick() {
    const left = deadline - Date.now(); // z zegara, nie z licznika – uśpiona karta nie oszuka
    countdown.textContent = format(left);
    if (left <= 0) expired();
  }

  // F6: okno ostrzeżenia = sesja jeszcze ważna; niezapisaną treść raportu zapisujemy jak
  // „Zapisz treść”, więc wylogowanie po odliczaniu niczego nie gubi
  async function autosave() {
    const form = document.querySelector("form[data-dirty-guard]");
    if (!form || form.dataset.dirty !== "1") return;
    try {
      const response = await fetch(form.action, { method: "POST", body: new FormData(form) });
      if (response.ok) {
        form.dataset.dirty = "";
        form.dispatchEvent(new Event("saved"));
        document.getElementById("session-autosaved").hidden = false;
      }
    } catch {
      // brak sieci – zostaje ostrzeżenie przeglądarki przy opuszczaniu strony
    }
  }

  function warn() {
    autosave();
    deadline = Date.now() + confirmMs;
    tick();
    dialog.showModal();
    tickTimer = setInterval(tick, 1000);
  }

  function start() {
    clearTimeout(warnTimer);
    clearInterval(tickTimer);
    warnTimer = setTimeout(warn, idleMs);
  }

  document.addEventListener("input", () => {
    if (dialog.open || Date.now() - lastPing < pingEveryMs) return;
    lastPing = Date.now();
    fetch("/sesja/przedluz", { method: "POST", headers: csrfHeaders }).then((response) => {
      if (response.ok) start();
    });
  });

  dialog.addEventListener("cancel", (event) => event.preventDefault()); // Esc nie zamyka
  document.getElementById("session-extend").addEventListener("click", async () => {
    const response = await fetch("/sesja/przedluz", { method: "POST", headers: csrfHeaders });
    if (!response.ok) return expired();
    lastPing = Date.now();
    dialog.close();
    start();
  });
  start();
})();
