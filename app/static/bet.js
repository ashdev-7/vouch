// The game on the first page: bet on a rule, then replay its recorded tests.
const bets = [...document.querySelectorAll(".bet")];
const still = matchMedia("(prefers-reduced-motion: reduce)").matches;
let right = 0;

function replay(bet, guess) {
  const tests = JSON.parse(bet.dataset.tests);
  const [line, count, what, said, did] = [".idle ~ .trace", ".count", ".what", ".rule-said", ".program-did"].map((name) => bet.querySelector(name));
  const time = still ? 0 : Math.min(5200, Math.max(2600, tests.length * 190));
  const begin = performance.now();
  line.style.clipPath = "inset(0 100% 0 0)";
  bet.classList.add("running");
  bet.querySelectorAll("[data-bet]").forEach((button) => (button.disabled = true));

  function step(now) {
    const part = time ? Math.min(1, (now - begin) / time) : 1;
    const n = Math.min(tests.length - 1, Math.floor(part * tests.length));
    const agrees = tests[n][1] === tests[n][2];
    line.style.clipPath = `inset(0 ${100 - part * 100}% 0 0)`;
    count.textContent = `Test ${n + 1} of ${tests.length}`;
    what.textContent = `Try: ${tests[n][0]}`;
    said.textContent = tests[n][1];
    did.textContent = tests[n][2];
    bet.classList.toggle("spiking", !agrees);
    if (part < 1) requestAnimationFrame(step);
    else finish(bet, guess, tests.length);
  }
  requestAnimationFrame(step);
}

function finish(bet, guess, total) {
  const won = guess === bet.dataset.holds;
  right += won;
  bet.classList.replace("running", "done");
  bet.querySelector(".count").textContent = bet.dataset.holds === "yes" ? `All ${total} tests agree` : `Test ${total} does not agree`;
  bet.querySelector(".score-line").textContent = won ? "You called it." : "It got you.";
  bet.querySelector(".bet-ask").hidden = true;
  bet.querySelector(".bet-answer").hidden = false;
  bet.querySelector("[data-next]").focus({ preventScroll: true });
}

function open(n) {
  bets.forEach((bet, i) => (bet.hidden = i !== n));
  if (n === bets.length - 1) bets[n].querySelector(".final").textContent = `You got ${right} of ${n} right`;
}

bets.forEach((bet, n) => {
  bet.addEventListener("click", (event) => {
    const button = event.target.closest("button");
    if (!button) return;
    if (button.dataset.bet) replay(bet, button.dataset.bet);
    else if ("next" in button.dataset) open(n + 1);
    else location.reload();
  });
});
if (bets.length) document.body.classList.add("can-play");
