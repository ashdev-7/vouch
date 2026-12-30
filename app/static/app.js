// Small helpers for the review page. Everything also works without them.
const queue = document.querySelector(".queue");
if (queue) {
  const here = queue.querySelector(".here");
  if (here) queue.scrollTop = here.offsetTop - queue.clientHeight / 3;

  const search = document.getElementById("find-rule");
  search.addEventListener("input", () => {
    const wanted = search.value.toLowerCase();
    for (const row of queue.querySelectorAll("a")) row.hidden = !row.textContent.toLowerCase().includes(wanted);
  });

  document.addEventListener("keydown", (event) => {
    if (event.target.matches("input, textarea, select") || event.ctrlKey || event.metaKey || event.altKey) return;
    const link = { j: "next", k: "previous" }[event.key];
    if (link) document.querySelector(`[data-go=${link}]`)?.click();
  });
}
