# Phone Files — Android Wireless File Manager for Mac

**Connect your Android phone to your Mac or MacBook over Wi-Fi.** Browse files, open PDFs, transfer files both ways and mirror the screen, all without a USB cable.

A small Mac app for opening your Android phone's files over Wi-Fi, without cables or "send to Mac" steps. Browse folders, open PDFs right away, copy files both ways, and mirror the phone's screen.

I built it to read my study PDFs, which live on my phone, directly on my Mac. It works with any Android 11+ phone that has **Wireless debugging**. I've tested it on a Nothing Phone (3a).

## Features

- **Browse phone storage** over Wi-Fi, using Android's built-in wireless debugging (adb).
- **Open PDFs instantly** in a reader window. Each file is copied once and kept in a local cache, so opening it again takes a fraction of a second.
- **Find all PDFs** on the phone at once, newest first.
- **Pin folders** and see **recently opened files** in the sidebar.
- **Preview** opens a file in macOS Preview. **Save** copies it to `~/Downloads/Phone Files`.
- **Upload** sends files to the phone: drag them onto the window or use the Upload button.
- **Mirror the screen** with [scrcpy](https://github.com/Genymobile/scrcpy), including sound. You can control the phone with mouse and keyboard, choose a quality preset, turn the phone's screen off while mirroring, and keep the mirror window on top.
- **Easy pairing:** scan a QR code once. After that the app finds the phone by itself, even though the wireless debugging port changes each time.

## Requirements

- macOS 12 or later (Apple Silicon or Intel)
- Xcode Command Line Tools, to build the app: `xcode-select --install`
- [Homebrew](https://brew.sh) packages:

```bash
brew install android-platform-tools scrcpy python
```

- An Android 11+ phone on the **same Wi-Fi** as the Mac

## Install

```bash
git clone https://github.com/nadim-titanz/android-wireless-file-manager-mac.git
cd android-wireless-file-manager-mac
./build_app.sh
```

This compiles the app and installs **Phone Files** into `/Applications`. Open it from Spotlight (⌘Space → "Phone Files") and keep it in the Dock if you like.

To run it without building the app, use `python3 phonefiles.py`. It opens in your browser at http://127.0.0.1:8765.

## First connection

1. On the phone, turn on **Developer options**: Settings → About phone → tap **Build number** 7 times.
2. Go to Settings → System → Developer options → turn on **Wireless debugging**.
3. In Phone Files, click **Connect phone** → **Pair with QR**. On the phone, tap **Pair device with QR code** and scan.
   If you're offline, the QR code can't load. Use **Pair with code** instead.

You only pair once. After that, turn on Wireless debugging and open the app, and it connects by itself.

## Mirror controls

In the mirror window:

| Action | Does |
|---|---|
| Click | Tap |
| Scroll | Swipe |
| Right-click | Back |
| Middle-click | Home |
| Typing | Text input |
| ⌘F | Fullscreen |

See the [scrcpy shortcuts](https://github.com/Genymobile/scrcpy/blob/master/doc/shortcuts.md) for more.

## How it works

```
Phone Files.app (Swift + WebKit window)
   └─ phonefiles.py  — local server on 127.0.0.1:8765 (Python standard library only)
        ├─ adb       — lists folders, copies files, pairs and connects over Wi-Fi
        └─ scrcpy    — screen mirroring
```

- `phonefiles.py`: the local server and all phone operations.
- `index.html`: the interface.
- `app/main.swift`: the native Mac window. It starts the server and stops it when you quit.
- `app/icon.swift`: draws the app icon.
- `build_app.sh`: builds and installs the `.app`.

After changing any file, run `./build_app.sh` again.

## Privacy and security

- Everything stays between your Mac and your phone. Nothing is uploaded to the internet. The only outside request is one script, which loads the QR code generator from cdnjs.
- The server listens only on `127.0.0.1`, so other devices on your network can't reach it.
- It accepts requests only from its own page. Other websites open in your browser can't use it (requests from other sites and DNS-rebinding tricks are blocked).
- Opened files are cached in `~/Library/Caches/PhoneFiles`, up to about 2 GB, with the oldest removed first. Delete that folder at any time.
- Wireless debugging gives full adb access to the phone. Turn it off when you're on public Wi-Fi.

## Troubleshooting

- **The phone isn't found:** check that Wireless debugging is ON and that both devices are on the same Wi-Fi. Some routers block devices from seeing each other ("client isolation" or "AP isolation"), so try a home network or a phone hotspot. You can also type the IP:port shown at the top of the Wireless debugging screen in the **Already paired** tab.
- **The phone shows "offline" or "unauthorized":** turn Wireless debugging off and on again, then press Connect. If that fails, pair again.
- **Mirror doesn't start:** unlock the phone and try **Smooth** quality. Details are in `~/Library/Logs/PhoneFiles-mirror.log`.
- **App logs:** `~/Library/Logs/PhoneFiles.log`.
- **Edits made in Preview** stay on the Mac copy. Use Upload to send the edited file back to the phone.

## License

[MIT](LICENSE): free to use, change and share.
