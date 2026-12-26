// The SDM button on videos: it comes with the mouse, one click takes the best quality,
// the arrow shows all qualities.
(() => {
  const api = globalThis.browser || chrome;
  const NAVY = "#0d2a5c", BLUE = "#1e73d8", GREEN = "#2e9e44", RED = "#c5221f";
  const css = (element, style) => Object.assign(element.style, style); // works on pages with a strict CSP
  const make = (tag, style, text = "") => {
    const element = document.createElement(tag);
    css(element, style);
    element.textContent = text;
    return element;
  };

  const host = document.createElement("sdm-video-button");
  css(host, { all: "initial", position: "fixed", zIndex: "2147483647", display: "none", opacity: "0", transition: "opacity .15s" });
  const root = host.attachShadow({ mode: "open" });
  const font = "600 13px/1 'Segoe UI',system-ui,sans-serif";
  const bar = make("div", { display: "flex", borderRadius: "8px", overflow: "hidden", boxShadow: "0 2px 10px rgba(0,0,0,.45)",
                            border: "1px solid rgba(255,255,255,.35)", width: "max-content", marginLeft: "auto" });
  const plain = { border: "0", margin: "0", color: "#fff", font, cursor: "pointer", background: NAVY };
  const main = make("button", { ...plain, padding: "9px 12px" }, "⬇ Download video");
  const arrow = make("button", { ...plain, padding: "9px 10px", borderLeft: "1px solid rgba(255,255,255,.3)" }, "▾");
  arrow.setAttribute("aria-label", "All qualities");
  const menu = make("div", { display: "none", marginTop: "4px", background: "#fff", color: "#111", borderRadius: "8px", overflow: "auto",
                             maxHeight: "300px", boxShadow: "0 4px 16px rgba(0,0,0,.45)", font: "13px/1.3 'Segoe UI',system-ui,sans-serif",
                             textAlign: "left", padding: "4px 0", minWidth: "210px" });
  bar.append(main, arrow);
  root.append(bar, menu);
  for (const button of [main, arrow]) {
    button.addEventListener("mouseenter", () => !state.busy && css(button, { background: BLUE }));
    button.addEventListener("mouseleave", () => css(button, { background: state.colour }));
  }

  // what is known about the video of this page address
  let state = { page: "", colour: NAVY, busy: false, result: null, loading: null };
  const fresh = () => {
    if (state.page === location.href) return;
    clearTimeout(back);
    state = { page: location.href, colour: NAVY, busy: false, result: null, loading: null };
    menu.style.display = "none";
    paint();
  };
  let back = 0;
  const label = () => "⬇ Download " + ((state.result && state.result.ok && state.result.bestLabel) || "video");
  function paint(text = label(), colour = NAVY) {
    state.colour = colour;
    main.textContent = text;
    for (const button of [main, arrow]) css(button, { background: colour });
  }
  function say(text, colour, seconds = 4) {
    paint(text, colour);
    clearTimeout(back);
    back = setTimeout(() => paint(), seconds * 1000);
    lastMove = Date.now() + seconds * 1000 - 2000; // stay visible while the message shows
  }

  const send = async (message) => {
    try {
      return (await api.runtime.sendMessage({ url: location.href, title: document.title, ...message })) || { ok: false };
    } catch {
      return { ok: false, error: "Please refresh this page" };
    }
  };

  function look(early = false) {
    const mine = state;
    if (mine.result && mine.result.ok) return Promise.resolve(mine.result);
    mine.loading ||= send({ action: "formats", early }).then((result) => {
      mine.loading = null;
      mine.result = result;
      if (mine === state && !mine.busy && result.ok) paint();
      return result;
    });
    return mine.loading;
  }

  async function download(choice, quick) {
    const mine = state;
    menu.style.display = "none";
    mine.busy = true;
    clearTimeout(back);
    paint("Please wait...", BLUE);
    const known = await look();
    const answer = known.ok
      ? await send({ action: "download", choice: choice || known.best, quick, stream: known.stream }) : known;
    mine.busy = false;
    if (mine !== state) return;
    if (answer.ok) return say(quick ? "✓ Added to SDM" : "✓ Opened in SDM", GREEN);
    if (answer.error === "SDM is not running") {
      say("SDM is not running", RED, 8);
      return show([["Click here to start SDM", () => (location.href = "sdm:start")]]); // the installer registers this link
    }
    say("No video found here", RED, 6);
    show([[String(answer.error || "Not available").slice(0, 160), null],
          ["Private video, or a hidden one? Click the SDM button in the browser's toolbar.", null]]);
  }

  function show(rows) {
    menu.replaceChildren(...rows.map(([text, action]) => {
      const row = make("div", { padding: "7px 14px", cursor: action ? "pointer" : "default", maxWidth: "330px", color: "#111" }, text);
      if (action) {
        row.addEventListener("mouseenter", () => css(row, { background: "#dbe9fb" }));
        row.addEventListener("mouseleave", () => css(row, { background: "" }));
        row.addEventListener("click", (event) => {
          event.stopPropagation();
          if (!event.isTrusted) return; // the page itself must not start downloads
          menu.style.display = "none";
          action();
        });
      }
      return row;
    }));
    menu.style.display = "block";
  }

  const pressed = (button, action) => button.addEventListener("click", (event) => {
    event.preventDefault();
    event.stopPropagation();
    if (event.isTrusted && !state.busy) action();
  });
  pressed(main, () => download("", true));
  pressed(arrow, async () => {
    if (menu.style.display === "block") return void (menu.style.display = "none");
    const mine = state;
    show([["Getting quality list...", null]]);
    const known = await look();
    if (mine !== state || menu.style.display !== "block") return;
    if (!known.ok) return download();
    show(known.choices.map((c, i) => [`${i + 1}. ${c.label}`, () => download(c.id, false)]));
  });
  for (const type of ["pointerdown", "mousedown", "pointerup", "mouseup", "dblclick"])
    host.addEventListener(type, (event) => event.stopPropagation()); // not a click on the player

  // ---- where it is
  let video = null, lastMove = 0, mouse = null, drawing = false;
  const inside = (r, x, y) => x >= r.left && x <= r.right && y >= r.top && y <= r.bottom;
  const big = (r) => r.width > 200 && r.height > 112 && r.bottom > 0 && r.top < innerHeight;

  function under(x, y) {
    return [...document.querySelectorAll("video")]
      .map((v) => [v, v.getBoundingClientRect()])
      .filter(([, r]) => big(r) && inside(r, x, y))
      .sort((a, b) => b[1].width * b[1].height - a[1].width * a[1].height)[0]?.[0];
  }

  function draw() {
    const box = video && video.isConnected && video.getBoundingClientRect();
    const open = menu.style.display === "block" || state.busy;
    if (!box || !big(box) || document.fullscreenElement || (!open && Date.now() - lastMove > 2000)) {
      drawing = false;
      css(host, { opacity: "0", display: "none" });
      menu.style.display = "none";
      return;
    }
    fresh();
    if (host.parentNode !== document.documentElement) document.documentElement.append(host);
    css(host, { display: "block", opacity: "1", top: Math.max(box.top + 12, 8) + "px",
                right: Math.max(document.documentElement.clientWidth - box.right + 12, 8) + "px" });
    requestAnimationFrame(draw); // follows the video while the page scrolls
  }

  document.addEventListener("pointermove", (event) => {
    if (!event.isTrusted) return;
    const waiting = mouse;
    mouse = event;
    if (!waiting) requestAnimationFrame(() => {
      const { clientX: x, clientY: y } = mouse;
      const own = mouse.composedPath().includes(host);
      mouse = null;
      const found = own ? video : under(x, y);
      if (!found) return;
      video = found;
      lastMove = Math.max(lastMove, Date.now());
      if (own && !state.busy) look(true); // the mouse is on the button: get the qualities ready
      if (!drawing) {
        drawing = true;
        draw();
      }
    });
  }, { capture: true, passive: true });

  // store: start
  // YouTube: read the quality list early, so one click is enough
  let seen = "", since = 0, fetched = "";
  setInterval(() => {
    const page = location.href;
    if (page !== seen) [seen, since] = [page, Date.now()];
    if (!/(^|\.)youtube\.com$/.test(location.hostname) || !/^\/(watch|shorts)/.test(location.pathname)) return;
    if (document.hidden || fetched === page || Date.now() - since < 1500) return;
    fetched = page;
    fresh();
    look(true);
  }, 1000);
  // store: end

  // ---- for the right-click menu and the popup
  api.runtime.onMessage.addListener((message, sender, reply) => {
    if (message.action === "page") reply({ url: location.href, title: document.title });
    if (message.action === "links") {
      const chosen = getSelection();
      const links = [...document.links].filter((a) => chosen.containsNode(a, true)).map((a) => a.href);
      reply([...new Set(links)].filter((link) => /^https?:/.test(link)));
    }
  });
})();
