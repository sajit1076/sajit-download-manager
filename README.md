# Sajit Download Manager (SDM)

![SDM](banner.png)

Copyright (c) 2026 Sajit Hasan

Free, open source (MIT) download manager for Windows and Mac (beta).

- Up to 64 connections per file, several downloads at the same time, pause and resume, queue and scheduler
- Tries again by itself, and goes on with a new link when the old one has expired
- Videos through yt-dlp, with quality choice, MP3 and subtitles
- Browser button on videos, many links at once, and (if you turn it on) files that need a login

**Install:** [Windows](#install-on-windows) | [Mac (beta)](#install-on-mac-beta)

# After installing: add SDM to your browser
SDM does not get its browser button by itself. **It takes one minute and is needed only once.**
From version 3.8.1 SDM opens a page with these steps and Copy buttons at its first start (later: SDM > **Options > Add to browser**).

**Chrome, Edge, Brave on Windows**

1. Open a new tab, paste this address and press Enter (Edge: `edge://extensions`, Brave: `brave://extensions`):
   ```
   chrome://extensions
   ```
2. Turn on **Developer mode** (Chrome and Brave: top right, Edge: left side).
3. Click **Load unpacked**.
4. Paste this in the **Folder** box at the bottom of the window and click **Select Folder**:
   ```
   %LOCALAPPDATA%\Programs\SDM\extension
   ```
5. Refresh the pages that are already open, point at a video and click **Download video**.

**Firefox on Windows:** SDM asks by itself. Click **Add to Firefox**, then **Add**.
**Mac:** see step 5 of [Install on Mac](#install-on-mac-beta).

## Install on Windows
**Easy way:** open PowerShell (Start menu, type `PowerShell`), paste this and press Enter:

```powershell
irm https://raw.githubusercontent.com/sajit1076/sajit-download-manager/main/install.ps1 | iex
```

It downloads the latest `SDM-Setup.exe` from Releases, checks its SHA-256 (when GitHub provides it) and installs it.
Then [add SDM to your browser](#after-installing-add-sdm-to-your-browser).

**By hand:**
1. Download `SDM-Setup.exe` from the [Releases page](https://github.com/sajit1076/sajit-download-manager/releases/latest) and open it.
2. If Windows shows "Windows protected your PC", click **More info > Run anyway**.
3. Follow the steps. The first time, SDM downloads yt-dlp, FFmpeg and Deno.

SDM is not code signed yet, so Smart App Control can still block it. If it blocks only FFmpeg, SDM (from 3.8.1) joins
the video and sound of MP4 videos itself, and saves MP3 downloads as `.m4a`.

**From the source code:** double-click `START.bat`.

## Install on Mac (beta)
> The Mac version is built and tested automatically on GitHub, but few people have used it yet.
> Please report problems in [Issues](https://github.com/sajit1076/sajit-download-manager/issues).

**1. Choose the right file.** Click the Apple menu > **About This Mac**:

| It says | Download from the [Releases page](https://github.com/sajit1076/sajit-download-manager/releases/latest) |
|---|---|
| Chip: Apple M1, M2, M3 or newer | `SDM-mac-arm64.dmg` |
| Processor: Intel | `SDM-mac-x64.dmg` |

The Mac files are available from version 3.7. They are added to a new release after their own test, so for a short time
the newest release can be without them: then take the Mac file of the release before it.

**2. Install.** Open the `.dmg` and drag **SDM** onto **Applications**.

**3. Allow SDM (once per version).** SDM is not signed with an Apple certificate, so macOS stops it the first time:
1. Open SDM from Applications. On the warning click **Done**, not **Move to Trash**.
2. Open **System Settings > Privacy & Security** and scroll down to **Security**.
3. Next to the message about SDM click **Open Anyway**, enter your Mac password and click **Open Anyway** again.

**4. Wait for the first download.** SDM gets yt-dlp, FFmpeg and Deno, then says "All required files are ready."

**5. Add the browser button (Chrome, Edge, Brave).**
1. Drag the folder **SDM Browser Extension** from the `.dmg` to **Documents** and keep it there.
2. Open `chrome://extensions` (Edge: `edge://extensions`, Brave: `brave://extensions`) and turn on **Developer mode**.
3. Click **Load unpacked** and choose that folder.

Good to know:
- Closing the window only hides SDM. Click its Dock icon to see it again, or **SDM > Quit** to close it.
- Start with the Mac: **System Settings > General > Login Items > + > SDM**.
- Update: SDM opens the download page; drag the new version onto Applications again.
- Remove: quit SDM, move it to the Trash and delete `~/Library/Application Support/SDM`.
- Not in the Mac version yet: menu bar icon, turning the computer off after downloads, the Firefox add-on.

## Using the browser extension
How to add it: [After installing](#after-installing-add-sdm-to-your-browser).
- Point at a video and click **Download video** for the best quality, or the arrow for all qualities.
- File downloads open the **Download File Info** dialog.
- When an update also changes the extension, SDM opens a page that shows how to update it (click its reload arrow).
- **Firefox:** if SDM did not ask, use SDM > **Options > Add to Firefox**.

**Login files and hidden videos (off until you turn it on):** click the SDM button in the browser's toolbar >
**Turn on**. SDM then gets the cookies of the site you download from. They go only to SDM on your computer, are never
saved in its list, and are used only for that download. In Chrome, Edge and Brave this also lets the browser start SDM.

## Use responsibly
Download only your own content or content you have permission to save.
DRM protected videos are not supported.

## Build SDM-Setup.exe
Upload this repository to GitHub, open **Actions > Build Sajit Download Manager > Run workflow**,
then download the `SDM-Setup` artifact (`SDM-Setup-signed` once signing is set up). Attach it to a Release to share it.

Release: push a tag such as `v3.8` (the same number as in `version.txt`). `SDM-Setup.exe` is published when its tests pass,
and both `.dmg` files are added when the Mac tests pass.

Firefox: add repository secrets `AMO_KEY` and `AMO_SECRET` (from addons.mozilla.org)
so the build can get the extension signed. Without them the installer has no Firefox add-on.
Whenever the extension changes, set `version` in both `extension/manifest.json` and `extension-firefox/manifest.json`
to the number in `version.txt`. Do not change it otherwise: SDM then asks the user to update the extension.

Edge: upload `SDM-extension-store.zip` (a workflow artifact) to Edge Add-ons, then put the
extension ID in `EdgeId` in `installer.iss`.

## Publishing an update
1. Put `username/repository` in `repo.txt` (once; the repository must be public).
2. Raise the number in `version.txt` (for example 3.2).
3. Write what changed in `RELEASE_NOTES.md`, one line with `- ` for each point (the update window shows these lines), and push the source to GitHub (`BUILD.bat` makes a test build).
4. Push a tag with the same number: `git tag v3.2`, then `git push origin v3.2`. GitHub builds and tests SDM for Windows and Mac and publishes the release only if everything passes.

Installed copies show the update window within 6 hours, at each start and at each new download.

## Code signing

SDM is not code signed yet, so Windows may show a warning or block it.
Download it only from the [Releases page](https://github.com/sajit1076/sajit-download-manager/releases).

## Privacy Policy

Sajit Download Manager does not collect, store, or transmit any personal data, usage analytics, or telemetry. This program will not transfer any information to other networked systems unless specifically requested by the user (downloading user-specified URLs), or required for its documented functionality (downloading `yt-dlp`, `FFmpeg`, and `Deno` and their updates, and checking GitHub Releases for application updates).

The browser extension sends links, page titles and page addresses of what you download only to SDM on your own computer (127.0.0.1). If you click **Turn on**, it also sends the cookies of the site you download from, for that download only. Nothing is sent to the developer or to anyone else.

## License

This project is licensed under the MIT License — see the [LICENSE](LICENSE) file for details.
