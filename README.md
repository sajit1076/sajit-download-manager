# Sajit Download Manager (SDM)

![SDM](banner.png)

Copyright (c) 2026 Sajit Hasan

Free, open source (MIT) download manager for Windows: up to 64 connections,
pause/resume, queue, scheduler, and video downloads through yt-dlp.

## Install with one command
Open PowerShell and paste:

```powershell
irm https://raw.githubusercontent.com/sajit1076/sajit-download-manager/main/install.ps1 | iex
```

It downloads the latest `SDM-Setup.exe` from Releases, checks its SHA-256 (when GitHub provides it) and installs it.
SDM is not code signed yet, so Smart App Control can still block it.

## Run
1. Double-click `START.bat` (or build the installer with `BUILD.bat`).
2. The first time, SDM downloads yt-dlp, FFmpeg and Deno.

## Browser extension (Chrome, Edge, Brave)
1. Open `chrome://extensions`, turn on **Developer mode**, **Load unpacked**, choose `extension`.
2. Keep SDM open. On a video, click **Download this video** and pick a quality.
3. File downloads open the **Download File Info** dialog.

## Use responsibly
Download only your own content or content you have permission to save.
DRM protected videos are not supported.

## Build SDM-Setup.exe
Upload this repository to GitHub, open **Actions > Build Sajit Download Manager > Run workflow**,
then download the `SDM-Setup` artifact (`SDM-Setup-signed` once signing is set up). Attach it to a Release to share it.

Firefox: add repository secrets `AMO_KEY` and `AMO_SECRET` (from addons.mozilla.org)
so the build can get the extension signed. Without them the installer has no Firefox add-on.

## Publishing an update
1. Put `username/repository` in `repo.txt` (once; the repository must be public).
2. Raise the number in `version.txt` (for example 3.2).
3. Push the source to GitHub and run the workflow (`BUILD.bat` makes an unsigned test build).
4. On GitHub: **Releases > Draft a new release**, tag `v3.2`, attach `SDM-Setup.exe` from the workflow, publish.

Installed copies show **Update available** within 6 hours or at the next start.

## Code signing

SDM is not code signed yet, so Windows may show a warning or block it.
Download it only from the [Releases page](https://github.com/sajit1076/sajit-download-manager/releases).

## Privacy Policy

Sajit Download Manager does not collect, store, or transmit any personal data, usage analytics, or telemetry. This program will not transfer any information to other networked systems unless specifically requested by the user (downloading user-specified URLs), or required for its documented functionality (downloading `yt-dlp`, `FFmpeg`, and `Deno` on first run, and checking GitHub Releases for application updates).

## License

This project is licensed under the MIT License — see the [LICENSE](LICENSE) file for details.
