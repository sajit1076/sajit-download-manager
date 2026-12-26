# PyInstaller recipe for SDM.app (see .github/workflows/mac.yml)
from pathlib import Path

version = Path("version.txt").read_text().strip()
files = [("version.txt", "."), ("repo.txt", "."), ("logo.png", "."), ("banner.png", "."),
         ("LICENSE", "."), ("icons", "icons")]
a = Analysis(["downloader.pyw"], datas=files, hiddenimports=["selftest", "tour"], excludes=["pystray", "PIL"])
exe = EXE(PYZ(a.pure), a.scripts, exclude_binaries=True, name="SDM", console=False)
app = BUNDLE(
    COLLECT(exe, a.binaries, a.datas, name="SDM"),
    name="SDM.app", icon="logo.ico", version=version,
    bundle_identifier="io.github.sajit1076.sdm",
    info_plist={
        "CFBundleDisplayName": "Sajit Download Manager",
        "NSHumanReadableCopyright": "Copyright (c) 2026 Sajit Hasan",
        "NSHighResolutionCapable": True,
        # SDM has its own dark theme; mixed with the dark mode of the Mac it is half dark
        "NSRequiresAquaSystemAppearance": True,
        # the browser button "SDM is not running" opens this kind of link
        "CFBundleURLTypes": [{"CFBundleURLName": "SDM", "CFBundleURLSchemes": ["sdm"]}],
    })
