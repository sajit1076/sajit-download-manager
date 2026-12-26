const api = globalThis.browser || chrome;
// "Download this video" button with a quality list on the biggest visible video
const wrap = document.createElement("div");
const button = document.createElement("button");
const menu = document.createElement("div");
wrap.style.cssText = "position:fixed;z-index:2147483647;display:none;font:13px sans-serif;text-align:right";
button.style.cssText =
  "padding:6px 10px;border:0;border-radius:4px;background:#1e73d8;color:#fff;font:bold 13px sans-serif;cursor:pointer";
menu.style.cssText =
  "display:none;margin-top:2px;background:#fff;color:#111;border:1px solid #999;max-height:320px;overflow:auto;text-align:left";
button.textContent = "⬇ Download this video";
wrap.append(button, menu);

const ask = async (message) => {
  try {
    return (await api.runtime.sendMessage({ url: location.href, ...message })) || {};
  } catch {
    return { error: "Please refresh this page" };
  }
};

function row(text, onClick) {
  const item = document.createElement("div");
  item.textContent = text;
  item.style.cssText = "padding:6px 12px;cursor:pointer;white-space:nowrap";
  item.onmouseenter = () => (item.style.background = "#dbe9fb");
  item.onmouseleave = () => (item.style.background = "");
  item.onclick = (event) => {
    event.stopPropagation();
    if (event.isTrusted && onClick) onClick();
  };
  return item;
}

let shownFor = "";
button.addEventListener("click", async (event) => {
  event.preventDefault();
  event.stopPropagation();
  if (!event.isTrusted) return;
  if (menu.style.display === "block") return (menu.style.display = "none");
  const page = location.href;
  shownFor = page;
  menu.style.display = "block";
  menu.replaceChildren(row("Getting quality list..."));
  const result = await ask({ action: "formats" });
  if (page !== location.href) return;
  if (result.error === "SDM is not running")
    return menu.replaceChildren(
      row("SDM is not running. Click here to start it", () => {
        menu.style.display = "none";
        location.href = "sdm:start"; // the installer registers this link type
      })
    );
  if (!result.ok) return menu.replaceChildren(row(result.error || "Not available"));
  menu.replaceChildren(
    ...result.choices.map((c, i) =>
      row(`${i + 1}. ${c.label}`, () => {
        menu.style.display = "none";
        ask({ choice: c.id });
      })
    )
  );
});

// Read the quality list early, so it is ready when the button is clicked
let seen = "", since = 0, fetched = "";
function prefetch() {
  const page = location.href;
  if (page !== seen) [seen, since] = [page, Date.now()];
  const youtube = /(^|\.)youtube\.com$/.test(location.hostname);
  if (!youtube || !/^\/(watch|shorts)/.test(location.pathname)) return;
  if (document.hidden || fetched === page || Date.now() - since < 1500) return;
  fetched = page;
  ask({ action: "formats" });
}

setInterval(() => {
  const area = (r) => r.width * r.height;
  const box = [...document.querySelectorAll("video")]
    .map((v) => v.getBoundingClientRect())
    .filter((r) => r.width > 200 && r.height > 120 && r.bottom > 0 && r.top < innerHeight)
    .sort((a, b) => area(b) - area(a))[0];
  if (shownFor !== location.href) menu.style.display = "none";
  // like IDM: nothing on top of a full screen video
  if (!box || document.fullscreenElement) {
    menu.style.display = "none";
    wrap.style.display = "none";
    return;
  }
  if (wrap.parentNode !== document.documentElement) document.documentElement.appendChild(wrap);
  prefetch();
  wrap.style.display = "block";
  // below the top edge, so it does not sit on top of other download buttons
  wrap.style.top = Math.max(box.top + 40, 8) + "px";
  wrap.style.right = Math.max(innerWidth - box.right + 8, 8) + "px";
}, 1000);
