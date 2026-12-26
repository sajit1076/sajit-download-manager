// The window of the toolbar button
const api = globalThis.browser || chrome;
const $ = (id) => document.getElementById(id);
const firefox = api.runtime.getURL("").startsWith("moz-");
const ACCESS = { permissions: ["cookies", "webRequest", ...(firefox ? [] : ["nativeMessaging"])], origins: ["<all_urls>"] };
let tab, page;

const send = (message) => api.runtime.sendMessage({ tab: tab.id, incognito: tab.incognito, ...page, ...message });

async function status() {
  const hello = await send({ action: "hello" });
  $("status").textContent = hello ? `SDM ${hello.version || ""} is running` : "SDM is not running";
  $("start").hidden = Boolean(hello);
}

async function access() {
  const on = await api.permissions.contains(ACCESS);
  $("more").hidden = on;
  $("less").hidden = !on;
}

async function download(message, button) {
  button.disabled = true;
  $("note").textContent = "Please wait...";
  const answer = await send({ action: "download", ...message });
  $("note").textContent = answer.ok ? "✓ Opened in SDM" : answer.error || "SDM did not answer";
  button.disabled = false;
  status();
}

async function found() {
  const list = page ? await send({ action: "media" }) : [];
  $("found").hidden = !list.length;
  $("list").replaceChildren(...list.reverse().slice(0, 8).map((m) => {
    const button = document.createElement("button");
    const name = decodeURIComponent(new URL(m.url).pathname.split("/").pop() || new URL(m.url).hostname);
    button.textContent = `${m.kind === "stream" ? "Stream" : (m.size / 1048576).toFixed(1) + " MB"}: ${name}`;
    button.title = m.url;
    button.onclick = () => download({ stream: m.url }, button);
    return button;
  }));
}

$("page").onclick = () => download({}, $("page"));
$("start").onclick = async () => {
  $("status").textContent = "Starting SDM...";
  if (!(await send({ action: "start" }))) await api.tabs.update(tab.id, { url: "sdm:start" });
  setTimeout(status, 1500);
};
$("capture").onchange = () => api.storage.local.set({ capture: $("capture").checked });
$("on").onclick = () => api.permissions.request(ACCESS).then(access); // must be the first thing after the click
$("off").onclick = async (event) => {
  event.preventDefault();
  await api.permissions.remove(ACCESS);
  access();
};

(async () => {
  [tab] = await api.tabs.query({ active: true, currentWindow: true });
  try {
    page = await api.tabs.sendMessage(tab.id, { action: "page" }, { frameId: 0 });
  } catch {} // the browser's own pages
  if (!page) {
    $("page").disabled = true;
    $("note").textContent = "Open a web page first. If you just added SDM, refresh the page.";
  }
  $("capture").checked = (await api.storage.local.get({ capture: true })).capture;
  access();
  found();
  status();
})();
