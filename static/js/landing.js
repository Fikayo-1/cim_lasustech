// Landing page: the drawer, scroll reveal, the expanding cards, the changing heart question, the tilting leader cards.
(() => {
  const $ = (s, el = document) => el.querySelector(s);
  const $$ = (s, el = document) => [...el.querySelectorAll(s)];
  const calm = matchMedia("(prefers-reduced-motion: reduce)").matches;
  const fine = matchMedia("(hover: hover) and (pointer: fine)").matches;

  // Drawer on phones.
  const side = $("#side"), scrim = $("#scrim"), menu = $("#menu");
  const drawer = (open) => {
    side.classList.toggle("open", open); scrim.classList.toggle("on", open);
    menu.setAttribute("aria-expanded", String(open));
  };
  menu.onclick = () => drawer(!side.classList.contains("open"));
  scrim.onclick = () => drawer(false);
  $$(".side-nav a").forEach((a) => a.addEventListener("click", () => drawer(false)));
  addEventListener("keydown", (e) => { if (e.key === "Escape") drawer(false); });

  // Top bar turns solid once past the hero; the phone call-to-action shows after the hero and hides at the end.
  const topbar = $(".topbar"), mcta = $(".mobile-cta"), hero = $(".hero"), final = $(".final");
  const onScroll = () => {
    const y = scrollY;
    topbar.classList.toggle("solid", y > 40);
    const pastHero = y > hero.offsetHeight * .7;
    const atEnd = final.getBoundingClientRect().top < innerHeight;
    mcta.classList.toggle("show", pastHero && !atEnd);
  };
  addEventListener("scroll", onScroll, { passive: true });
  onScroll();

  // Sidebar highlights the section on screen.
  const links = new Map($$("[data-spy]").map((a) => [a.dataset.spy, a]));
  const spy = new IntersectionObserver((entries) => {
    entries.forEach((e) => {
      if (!e.isIntersecting) return;
      links.forEach((a) => a.classList.remove("active"));
      links.get(e.target.id)?.classList.add("active");
    });
  }, { rootMargin: "-45% 0px -50% 0px" });
  links.forEach((_, id) => { const s = document.getElementById(id); if (s) spy.observe(s); });

  // Reveal on scroll, staggered within each group.
  const groups = new Map();
  $$(".reveal").forEach((el) => {
    const p = el.parentElement;
    const i = groups.get(p) || 0; groups.set(p, i + 1);
    el.style.setProperty("--d", Math.min(i, 6));
  });
  const rev = new IntersectionObserver((entries) => entries.forEach((e) => {
    if (e.isIntersecting) { e.target.classList.add("in"); rev.unobserve(e.target); }
  }), { rootMargin: "0px 0px -8% 0px" });
  $$(".reveal").forEach((el) => rev.observe(el));

  // Expanding cards: hover on a mouse, tap or Enter otherwise.
  const cards = $$(".acc-card");
  const openCard = (c) => cards.forEach((x) => x.classList.toggle("open", x === c));
  cards.forEach((c) => {
    if (fine) c.addEventListener("mouseenter", () => openCard(c));
    c.addEventListener("click", () => openCard(c));
    c.addEventListener("keydown", (e) => { if (e.key === "Enter" || e.key === " ") { e.preventDefault(); openCard(c); } });
  });

  // "How's your heart?": the question keeps changing.
  const hq = $("#heart-q");
  const qs = hq ? JSON.parse(hq.dataset.questions || "[]") : [];
  let qi = 0;
  if (qs.length > 1 && !calm) setInterval(() => {
    if (document.hidden) return;
    hq.classList.add("out");
    setTimeout(() => { qi = (qi + 1) % qs.length; hq.textContent = qs[qi]; hq.classList.remove("out"); }, 450);
  }, 2600);

  // Leader cards tilt toward the pointer, with a soft light that follows it.
  if (fine && !calm) $$(".leader").forEach((card) => {
    card.addEventListener("pointermove", (e) => {
      const r = card.getBoundingClientRect();
      const x = (e.clientX - r.left) / r.width, y = (e.clientY - r.top) / r.height;
      card.style.transform = `rotateY(${(x - .5) * 12}deg) rotateX(${(.5 - y) * 10}deg) translateY(-8px) scale(1.03)`;
      card.style.setProperty("--mx", `${x * 100}%`); card.style.setProperty("--my", `${y * 100}%`);
    });
    card.addEventListener("pointerleave", () => { card.style.transform = ""; });
  });
})();
