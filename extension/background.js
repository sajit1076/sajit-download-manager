const APP = "http://127.0.0.1:47821/";

async function post(data) {
  try {
    const res = await fetch(APP, { method: "POST", body: JSON.stringify(data) });
    return await res.json();
  } catch {
    return { ok: false, error: "SDM is not running" };
  }
}
const send = async (data) => (await post(data)).ok === true;

chrome.downloads.onCreated.addListener(async (item) => {
  const url = item.finalUrl || item.url;
  if (item.state !== "in_progress" || item.byExtensionId || item.incognito) return;
  if (!/^https?:/.test(url)) return;
  try {
    await chrome.downloads.pause(item.id);
  } catch {
    return; // already finished
  }
  const taken = await send({ url, size: item.fileSize, direct: true });
  try {
    if (taken) await chrome.downloads.cancel(item.id);
    else await chrome.downloads.resume(item.id);
  } catch {}
});

chrome.runtime.onInstalled.addListener(() => {
  chrome.contextMenus.create({
    id: "easy",
    title: "Download with SDM",
    contexts: ["page", "link", "video", "audio"],
  });
});

chrome.contextMenus.onClicked.addListener((info, tab) => {
  // YouTube videos play from blob: addresses, so send the page link instead
  const src = info.srcUrl && info.srcUrl.startsWith("http") ? info.srcUrl : null;
  send({ url: info.linkUrl || src || tab.url, direct: false });
});

chrome.action.onClicked.addListener((tab) => send({ url: tab.url, direct: false }));

chrome.runtime.onMessage.addListener((message, sender, reply) => {
  post({ url: message.url, action: message.action, choice: message.choice }).then(reply);
  return true; // answer comes later
});
