// Z2M Device Tracker site: the narrow-screen menu, and search, type filter and sort on the ratings page.
// Everything works without it: the ratings are plain HTML, this only filters what's there.
(() => {
  const menu = document.querySelector(".menu");
  const side = document.getElementById("side");
  if (menu && side) {
    menu.addEventListener("click", () => {
      const open = side.classList.toggle("open");
      menu.setAttribute("aria-expanded", String(open));
    });
  }

  const filters = document.querySelector(".filters");
  if (!filters) return;
  filters.hidden = false;
  const q = document.getElementById("q");
  const sort = document.getElementById("sort");
  const type = document.getElementById("type");
  const groups = [...document.querySelectorAll(".group")];

  const keys = {
    reports: (a) => [-Number(a.dataset.reports), a.dataset.search],
    share: (a) => [-Number(a.dataset.share), -Number(a.dataset.reports), a.dataset.search],
    name: (a) => [a.dataset.search],
    latest: (a) => [-(Date.parse(a.dataset.latest) || 0), a.dataset.search],
  };
  const compare = (x, y) => {
    for (let i = 0; i < x.length; i++) {
      if (x[i] < y[i]) return -1;
      if (x[i] > y[i]) return 1;
    }
    return 0;
  };

  const apply = () => {
    const words = q.value.toLowerCase().split(/\s+/).filter(Boolean);
    const key = keys[sort.value] || keys.reports;
    for (const group of groups) {
      const list = group.querySelector(".models");
      if (!list) continue;
      const cards = [...list.children];
      cards.sort((a, b) => compare(key(a), key(b))).forEach((c) => list.appendChild(c));
      let shown = 0;
      for (const card of cards) {
        const hit =
          words.every((w) => card.dataset.search.includes(w)) &&
          (!type || !type.value || card.dataset.category === type.value);
        card.hidden = !hit;
        if (hit) shown++;
      }
      group.querySelector(".no-match").hidden = shown > 0 || cards.length === 0;
      const count = group.querySelector(".count");
      if (count) count.textContent = shown === cards.length ? String(shown) : `${shown} of ${cards.length}`;
    }
  };

  const params = new URLSearchParams(location.search);
  if (params.get("q")) q.value = params.get("q");
  if (type && params.get("type")) type.value = params.get("type");
  q.addEventListener("input", apply);
  sort.addEventListener("change", apply);
  if (type) type.addEventListener("change", apply);
  apply();
})();
