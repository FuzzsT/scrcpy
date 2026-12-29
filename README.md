# Scrcpy AIO — Android Control Center

Windows desktop GUI for authorized Android phones, tablets and Android TV devices. Independent controller using the official upstream scrcpy, ADB and Gnirehtet runtimes — not a fork of the scrcpy engine.

## Quick start

1. Open [GitHub Actions](https://github.com/FuzzsT/scrcpy/actions) and select a successful **Windows AIO** run.
2. Download the **Scrcpy-AIO-Windows-x64** artifact, extract the full archive (including its tools and _internal folders), and run Scrcpy-AIO.exe.
3. Enable USB debugging on devices you own/administer and approve the Android authorization prompt. For Wi-Fi, enable Wireless debugging and open **Network → Discover LAN devices / TCP 5555**, or enter the pairing and connection addresses manually.
4. The only newly ready device is selected automatically; otherwise select one or more ready devices in the left sidebar (Ctrl/Shift).
5. Use **Home** for the most common actions. **Mirror**, **PC → TV**, **Installed apps**, **Network**, and **Tools** provide the detailed controls. Click **Show activity log** (Ctrl+L) to expand messages, or F5 to refresh devices.

The device sidebar stays visible on all pages. The status bar reports sessions, relay and TV streaming independently. Controls requiring a ready Android device are disabled until one is selected. Double-click a ready device to start mirroring. The Installed apps page loads the selected device, and supports a right-click action menu.

### Run from source

Requires Python 3.12 and Windows. From this repository:

    py -3.12 setup_tools.py
    py -3.12 aio.py

The setup script downloads official pinned Windows releases and verifies SHA-256 before extraction. It refuses to overwrite an existing runtime directory. Use an empty destination or move the old tools folder aside before reinstalling.

For source tests: 

    py -3.12 -m unittest discover -s tests -v

## Features

| Feature | Implementation |
|---|---|
| Android mirroring / control | Native scrcpy 5.2 |
| USB / Wi-Fi | ADB device discovery, local adapter scan for TCP 5555, mDNS wireless debugging, manual pairing and connection |
| Multiple devices | Multi-selection, independent processes, eight concurrent sessions max |
| Video profiles | Balanced, Low latency, High quality, Device farm, 4K (hardware dependent) |
| Video troubleshooting | H.264 CPU decode, software renderer recovery, video settings, screenshot and session logs |
| Audio | Native scrcpy audio, audio-only mode, optional disable |
| Physical keyboard/mouse | UHID, control-only mode and USB OTG |
| Capture | MP4 recording and PNG screenshots |
| ADB tools | Shell, logcat, diagnostics, APK installation |
| Installed Apps | Search by package, launch, available activities, APK + split APK ZIP backup, third-party uninstall for current Android user |
| PC → Android display | Windows Miracast connection/Extend shortcuts; Sunshine/Moonlight launch and setup controls |
| PC → Android live stream | FFmpeg desktop/window capture, VLC video/playlist source, local HTTP MPEG-TS, Android VLC receiver |
| PC → Android Internet | Gnirehtet Rust 2.5.1, one relay, explicit USB device selection |
| VPN / KeyMapper | Open Android VPN settings; enter an installed application's package name to launch it |

Select multiple authorized devices using Ctrl or Shift. LAN discovery is user-initiated and does not automatically connect to devices. Pairing codes are not written to logs. No root required for normal mirroring; device restrictions and host USB/driver compatibility still apply.

## LAN discovery

1. Select **Network → Discover LAN devices / TCP 5555**.
2. Select your connected private IPv4 adapter (Ethernet or Wi-Fi). Choose **Scan LAN: TCP 5555 + mDNS** or **mDNS only**.
3. For an ADB connection service, select the result and press **Connect selected**. An open TCP 5555 result is only a candidate, not an ADB protocol identification; confirm that it is your own authorized Android device first.
4. For Android Wireless Debugging, open **Pair device with pairing code** on Android and scan mDNS. Select the pairing service, enter the six-digit code, then scan again and connect to the separate connection service.
5. If nothing is found, make sure devices share a local network and that Android Wireless Debugging or the authorized legacy ADB TCP mode is enabled. Access-point isolation, firewalls, and disabled mDNS can prevent discovery.

The TCP scan is restricted to RFC1918 addresses on the selected connected local adapter (one /24 or smaller), uses at most 32 concurrent short TCP connections, skips local PC addresses and is cancellable. It does not send ADB commands or try passwords. No external networks are scanned. mDNS discovery supports private IPv4 and unscoped ULA IPv6 endpoints; IPv6 link-local addresses with interface zones are not currently supported.

## Black screen troubleshooting

Select an online device, then choose **Home → Video troubleshooting** or **Mirror → Black screen / advanced video**.

1. Retry H.264 with CPU decoding. This disables hardware decoding and keeps the normal renderer.
2. If necessary, retry with the software renderer as well. Both compatibility profiles target 1280 px / 30 fps and override manually selected codecs and encoders. Existing mirror sessions are restarted; recordings are not forcibly stopped.
3. Capture a standard Android screenshot and compare it with the physical display. If Android itself returns black in a specific app, its capture policy or video surface may be responsible. No protected-content restrictions are modified.
4. List the device displays/encoders and open the latest scrcpy session log. Set a different display ID, Android encoder, hardware decoder or Windows renderer for the next normal mirror session if appropriate. Balanced and Low latency retain their original performance design.

## Installed Apps

Select exactly one online device, open **Installed apps** to load it, or use **Load / refresh**. The tab reads the current Android user and lists package names. Filter packages or enable the system-app list.

- **Open app:** query Android TV and standard launcher activities.
- **Activities:** lists launcher and activity-resolver entries reported by Android; not every manifest activity is guaranteed to be visible or externally launchable.
- **Backup APK / splits:** use Package Manager paths and ADB pulls to save all available base and split APKs in a ZIP with a SHA-256 manifest. The backup does not include app data, settings or accounts. Existing ZIPs are not overwritten.
- **Uninstall:** requires explicit confirmation, is restricted to third-party apps, and affects the loaded Android user only. App data for that user may be removed.

## PC → Android: wireless second display

Open **PC → TV** (also reachable from Mirror). This is separate from scrcpy's Android-to-PC direction.

- Miracast: enable a compatible receiver on the Android device, use the Windows wireless display picker (Win+K), then choose **Extend** in the Windows projection picker (Win+P). Availability depends on both devices' Miracast support.
- Sunshine/Moonlight: install Sunshine on Windows and Moonlight on the TV; launch the TV client and pair it with the host. Configure Sunshine to capture the real or separately installed virtual second Windows display for an extended desktop. The AIO opens the Sunshine local control panel and launches an installed Moonlight Android app.
- The AIO does not install a virtual display driver, implement its own Miracast receiver, or create a Windows monitor through ADB. If Miracast is unavailable, an independent virtual display driver or separate monitor is required for true extension; normal Sunshine streaming can mirror an existing screen.

## Live streaming: PC screen, Chrome window or VLC playlist → Android TV

Open **PC → TV** and choose **Stream entire desktop**, **Stream Chrome / app window**, or **Play video or VLC playlist** (or open Stream controls). Install [VLC for Android](https://www.videolan.org/vlc/download-android.html) on the TV first, then select the online TV in the main AIO device list.

1. Choose **Desktop** to capture the Windows desktop, **Window / Chrome / VLC** for an existing visible window, or **VLC playlist** for a local video or playlist (M3U/M3U8/XSPF/PLS). In playlist mode, select the file and AIO starts a separate VLC instance; use its normal playlist controls to advance tracks. VLC audio is transcoded together with video.
2. Screen/window capture requires a Windows FFmpeg build with gdigrab and libx264. Select an existing ffmpeg.exe or use the optional **Download FFmpeg** button (pinned upstream x64 archive, approximately 93 MB, SHA-256 verified before extraction, including the upstream license files). VLC playlist mode instead requires installed VLC for Windows. No FFmpeg or VLC executables are redistributed in the portable AIO artifact.
3. Choose quality and your local LAN adapter. For screen/window sound, select an available DirectShow Stereo Mix or a loopback input explicitly; otherwise capture is video-only. Avoid selecting a microphone unintentionally.
4. Click **Start & open on selected TV**. The app attempts to launch the installed Android VLC app using ADB. If the intent cannot be resolved, copy the URL and open it manually with VLC's network-stream option on the TV.
5. Windows may prompt to allow the app through its firewall. Allow only the intended private network. Keep the stream URL private. Use **Stop** to end capture and close its LAN listener.

The local MPEG-TS relay uses an ephemeral HTTP port, a random URL token and a private adapter binding; FFmpeg or VLC supplies MPEG-TS through a loopback UDP port. The relay supports at most four clients and bounds per-client buffering. There is no HLS segment delay; encoding, network and receiver buffering still add latency. Measured end-to-end delay depends on hardware and network and has not been validated on the V_BOX14. Minimized windows, protected video and some GPU-rendered surfaces may capture black; no DRM or capture restrictions are removed.

For an already playing browser tab or VLC playlist, native Google Cast (Chrome menu) or VLC **Playback → Renderer** is also available on compatible receivers. These modes are configured in the native application, not automatically controlled by AIO. The VLC playlist streaming mode controls the separate VLC instance it starts, not an already running player's playlist.

FFmpeg upstream build: [FFmpeg-Builds](https://github.com/FFmpeg-Builds/FFmpeg-Builds). If the pinned archive becomes unavailable, select a trusted locally installed Windows FFmpeg instead. VLC remains an external application.

## Profiles and limitations

- 4K and 60 fps are targets, not guaranteed rates. Actual speed and codec support depend on hardware, network and encoder. Default codec is H.264. Select H.265/AV1 only if the Android encoder supports it.
- Native audio supports Android 11 and newer (Android 11 requires an unlocked display at session start); apps or OS policy may restrict capture. Protected content is not bypassed.
- OTG works over USB only and has no display/audio. Windows USB drivers may require additional setup; see upstream OTG documentation.
- A low-bandwidth profile reduces resolution, frame rate and bitrate. Eight simultaneous sessions is a deliberately conservative local cap; there is no validated 500-device capacity or commercial device-farm implementation.
- Gnirehtet forwards IPv4 traffic over USB and requires explicit Android VPN authorization. It is not actively maintained; compatibility is not guaranteed. Stop clients before stopping the relay. Existing VPNs may conflict.
- Close a recording's scrcpy window normally so the MP4 container is finalized. The AIO does not forcibly terminate an active recording. Closing AIO can leave running processes open if explicitly confirmed.
- Files and session logs are stored locally under %LOCALAPPDATA%\ScrcpyAIO. Code does not upload data to a service.
- SOCKS5 configuration, custom key maps, game-specific automation, STF web farm, legacy sndcpy, and PC-to-Android-TV streaming (ATVM) are not bundled implementations. The generic installed-app launcher can open a user-installed SOCKS client or key mapper. They must be configured on Android. No game-specific anti-cheat bypass or multi-account automation.

## Architecture

    aio.py           Tkinter UI, async ADB operations, session manager, network controller
    aio_core.py      Argument profiles, validated endpoints and serials, device parsing
    aio_discovery.py  Local adapter detection, bounded TCP 5555 probe, mDNS parsing
    aio_discovery_ui.py  Interactive LAN discovery window
    aio_video_ui.py  Video compatibility and troubleshooting
    aio_apps.py      Package parsing, activity validation, split APK backup
    aio_apps_ui.py   Installed Apps tab
    aio_pc_display.py  Miracast and Sunshine/Moonlight controls
    aio_stream.py    FFmpeg/VLC command construction, verified optional runtime, LAN MPEG-TS relay
    aio_stream_ui.py  Source selection, streaming lifecycle and Android VLC receiver
    setup_tools.py   Version-pinned upstream runtime installer
    tests/           Unit tests for command construction and validation
    .github/workflows/windows-aio.yml
                    CI unit tests, Windows executable & Actions artifact

Distribution is through workflow artifacts, not public GitHub Releases. The project does not build the upstream Android server itself; it uses Genymobile's matching client/server release package.

## Upstream

- [scrcpy 5.2](https://github.com/Genymobile/scrcpy/releases/tag/v5.2)
- [scrcpy user documentation](https://github.com/Genymobile/scrcpy/tree/v5.2/doc)
- [Gnirehtet 2.5.1](https://github.com/Genymobile/gnirehtet/releases/tag/v2.5.1)
- [Android platform tools](https://developer.android.com/tools/adb)
- [Third-party notices](THIRD_PARTY.md)

Hardware functionality needs validation on real Android devices; CI checks the pure Python core and the packaged Windows runtimes only.

