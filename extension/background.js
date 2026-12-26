// SDM's browser extension. One file for Chrome (service worker) and Firefox (background script).
// Links go to the SDM program on this computer (127.0.0.1) and nowhere else.
const api = globalThis.browser || chrome;
const APP = "http://127.0.0.1:47821/";
const HOST = "io.github.sajit1076.sdm"; // lets the browser start SDM, see host.py
const STREAM = /\.(m3u8|mpd)([?#]|$)/i;

// ---- talking to SDM
async function ask(data) {
  try {
    const answer = await fetch(APP, { method: "POST", body: JSON.stringify(data) });
    return await answer.json();
  } catch {
    return null; // SDM is not running
  }
}

let starting = null;
function startSdm() {
  if (!api.runtime.sendNativeMessage) return Promise.resolve(false);
  starting ||= Promise.resolve()
    .then(() => api.runtime.sendNativeMessage(HOST, { action: "start" }))
    .then((answer) => Boolean(answer && answer.ok), () => false)
    .finally(() => (starting = null));
  return starting;
}

async function post(data, start = true) {
  let answer = await ask(data);
  if (!answer && start && (await startSdm())) answer = await ask(data);
  return answer || { ok: false, error: "SDM is not running" };
}

// ---- cookies, only after the user turned that on in the popup
async function auth(url, page, incognito) {
  const found = { referer: page || "", agent: navigator.userAgent, cookies: [] };
  if (api.cookies && !incognito) {
    try {
      found.cookies = (await api.cookies.getAll({ url })).map((c) => ({
        name: c.name, value: c.value, domain: c.domain, path: c.path,
        secure: c.secure, hostOnly: c.hostOnly, expires: c.expirationDate || 0,
      }));
    } catch {}
  }
  return found;
}

// ---- files the browser starts to download
// Read early: a small file is finished within a moment, and then it stays in the browser's own folder.
let settings = api.storage.local.get({ capture: true });
api.storage.onChanged.addListener(() => (settings = api.storage.local.get({ capture: true })));

api.downloads.onCreated.addListener(async (item) => {
  const url = item.finalUrl || item.url;
  if (item.state !== "in_progress" || item.byExtensionId || item.incognito) return;
  if (!/^https?:/.test(url) || !(await settings).capture) return;
  try {
    await api.downloads.pause(item.id);
  } catch {
    return; // already finished
  }
  const size = Math.max(item.fileSize || 0, item.totalBytes || 0);
  const taken = (await post({ url, size, direct: true, auth: await auth(url, item.referrer) })).ok === true;
  try {
    if (taken) {
      await api.downloads.cancel(item.id);
      await api.downloads.erase({ id: item.id });
    } else await api.downloads.resume(item.id);
  } catch {}
});

// ---- videos and streams that pages load (only after the user turned that on)
const media = new Map(); // tab -> [{ url, kind, size, at, page }]

function note(d) {
  if (d.tabId < 0 || d.incognito) return;
  if (d.type === "main_frame") return void media.delete(d.tabId);
  if (d.statusCode >= 400 || /(^|\.)(googlevideo|youtube)\.com$/.test(new URL(d.url).hostname)) return;
  const head = (name) => (d.responseHeaders || []).find((h) => h.name.toLowerCase() === name)?.value || "";
  const type = head("content-type").toLowerCase();
  const size = Number(head("content-range").split("/")[1] || head("content-length")) || 0;
  const stream = /mpegurl|dash\+xml/.test(type) || STREAM.test(new URL(d.url).pathname);
  if (!stream && !(/^(video|audio)\//.test(type) && size > 500000 && !/mp2t|iso\.segment/.test(type))) return;
  const list = media.get(d.tabId) || [];
  if (list.some((m) => m.url === d.url)) return;
  list.push({ url: d.url, kind: stream ? "stream" : type.split(";")[0], size, at: Date.now(),
              page: d.documentUrl || d.initiator || "" });
  media.set(d.tabId, list.slice(-40));
}

let watching = false;
function watch() {
  if (watching || !api.webRequest) return;
  watching = true;
  api.webRequest.onResponseStarted.addListener(
    note, { urls: ["<all_urls>"], types: ["main_frame", "xmlhttprequest", "media", "object", "other"] }, ["responseHeaders"]);
  api.tabs.onRemoved.addListener((id) => media.delete(id));
}
watch();
api.permissions.onAdded.addListener(watch);

// A player loads its main list first and the lists of the single qualities right after it.
function likely(tab) {
  const list = (media.get(tab) || []).filter((m) => m.kind === "stream");
  let first = list.at(-1);
  for (const m of [...list].reverse()) {
    if (first.at - m.at > 8000) break;
    first = m;
  }
  return first || (media.get(tab) || []).filter((m) => m.size).sort((a, b) => b.size - a.size)[0];
}

async function formats(message, tab) {
  const answer = await post({ action: "formats", url: message.url,
                              auth: await auth(message.url, message.url, tab.incognito) }, !message.early);
  if (answer.ok || answer.error === "SDM is not running") return answer;
  const found = likely(tab.id); // the page itself gave nothing: use what its player loaded
  if (!found) return answer;
  const second = await post({ action: "formats", url: found.url, stream: true,
                              auth: await auth(found.url, message.url, tab.incognito) });
  return second.ok ? { ...second, stream: found.url } : answer;
}

async function download(message, tab) {
  const known = message.stream && (media.get(tab.id) || []).some((m) => m.url === message.stream);
  if (message.stream && !known) return { ok: false, error: "Please play the video again" };
  const url = message.stream || message.url;
  return post({ url, stream: known, choice: message.choice, quick: message.quick, title: message.title, direct: false,
                auth: await auth(url, message.url, tab.incognito) });
}

// ---- right-click menu
api.runtime.onInstalled.addListener(async () => {
  await api.contextMenus.removeAll();
  api.contextMenus.create({ id: "easy", title: "Download with SDM", contexts: ["page", "link", "video", "audio", "image"] });
  api.contextMenus.create({ id: "links", title: "Download the links in the selection with SDM", contexts: ["selection"] });
});

api.contextMenus.onClicked.addListener(async (info, tab) => {
  const page = info.frameUrl || info.pageUrl;
  if (info.menuItemId === "links") {
    const links = await api.tabs.sendMessage(tab.id, { action: "links" }, { frameId: info.frameId || 0 });
    if (links && links.length) post({ action: "links", links, auth: await auth(page, page, tab.incognito) });
    return;
  }
  // blob: addresses only work inside the page, so send the page link instead
  const source = /^https?:/.test(info.srcUrl || "") ? info.srcUrl : null;
  const url = info.linkUrl || source || page;
  post({ url, direct: info.mediaType === "image" && url === source, auth: await auth(url, page, tab.incognito) });
});

// ---- messages from the page button and the popup
api.runtime.onMessage.addListener((message, sender, reply) => {
  const popup = (sender.url || "").startsWith(api.runtime.getURL("popup.html"));
  const tab = (!popup && sender.tab) || { id: message.tab, incognito: message.incognito };
  let work;
  if (message.action === "formats") work = formats(message, tab);
  else if (message.action === "download") work = download(message, tab);
  else if (popup && message.action === "hello") work = ask({ action: "hello" });
  else if (popup && message.action === "start") work = startSdm();
  else if (popup && message.action === "media") work = Promise.resolve(media.get(tab.id) || []);
  else return;
  work.then(reply, () => reply({ ok: false, error: "Something went wrong" }));
  return true; // the answer comes later
});
