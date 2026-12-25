# Sajit Download Manager (SDM)

![SDM](banner.png)

Copyright (c) 2026 Sajit Hasan

Free, open source (MIT) download manager for Windows: up to 64 connections,
pause/resume, queue, scheduler, and video downloads through yt-dlp.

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
Upload this repository to GitHub, open **Actions > Build SDM Setup > Run workflow**,
then download the `SDM-Setup` artifact. Attach it to a Release to share it.

Firefox: add repository secrets `AMO_KEY` and `AMO_SECRET` (from addons.mozilla.org)
so the build can get the extension signed. Without them the installer has no Firefox add-on.

## Publishing an update
1. Put `username/repository` in `repo.txt` (once; the repository must be public).
2. Raise the number in `version.txt` (for example 3.2).
3. Run `BUILD.bat`.
4. On GitHub: **Releases > Draft a new release**, tag `v3.2`, attach `Output\SDM-Setup.exe`, publish.

Installed copies show **Update available** within 6 hours or at the next start.

## Code Signing Policy

Free code signing provided by [SignPath.io](https://signpath.io/), certificate by [SignPath Foundation](https://signpath.org/).

### Team Roles
- **Author & Maintainer:** [@sajit1076](https://github.com/sajit1076)
- **Committers & Reviewers:** [@sajit1076](https://github.com/sajit1076)
- **Approvers:** [@sajit1076](https://github.com/sajit1076)

### Privacy Policy
Sajit Download Manager does not collect, store, or transmit any personal data, usage analytics, or telemetry. This program will not transfer any information to other networked systems unless specifically requested by the user (downloading user-specified URLs), or required for its documented functionality (downloading `yt-dlp`, `FFmpeg`, and `Deno` on first run, and checking GitHub Releases for application updates).

## License

This project is licensed under the MIT License — see the [LICENSE](LICENSE) file for details.
