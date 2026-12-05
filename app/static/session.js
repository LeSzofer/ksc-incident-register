// Sesja „30 + 5 min” (decyzja autora, DECYZJE-MODUL4.md): po 30 min bez działania okno
// „Czy nadal pracujesz?” z odliczaniem 5 min. „Tak” przedłuża sesję, brak reakcji – strona
// logowania. Serwer i tak unieważnia sesję po 35 min; ten skrypt tylko o tym uprzedza.
// shortcut: licznik każdej karty osobno – aktywność w innej karcie nie zatrzymuje okna tutaj.
(() => {
  const body = document.body;
  const idleMs = Number(body.dataset.sessionIdle) * 1000;
  const confirmMs = Number(body.dataset.sessionConfirm) * 1000;
  const dialog = document.getElementById("session-dialog");
  const countdown = document.getElementById("session-countdown");
  let warnTimer, tickTimer, deadline;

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

  function warn() {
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

  dialog.addEventListener("cancel", (event) => event.preventDefault()); // Esc nie zamyka
  document.getElementById("session-extend").addEventListener("click", async () => {
    const response = await fetch("/sesja/przedluz", { method: "POST", headers: csrfHeaders });
    if (!response.ok) return expired();
    dialog.close();
    start();
  });
  start();
})();
