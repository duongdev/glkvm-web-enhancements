# CLAUDE.md

This file provides guidance to Claude Code (claude.ai/code) when working with code in this repository.

## What this is

A Chromium MV3 browser extension that layers controls onto the **closed-source** GL.iNet GLKVM web UI (a minified Vue SPA served from the KVM device). The extension never has the SPA's source — it operates entirely by manipulating the live DOM and hooking browser media APIs.

## No build system

Vanilla JS/HTML/CSS, no bundler, no dependencies, no tests. Iterate by editing files directly.

- **Load/reload:** `chrome://extensions` → Developer mode → Load unpacked → select repo root. After edits, hit **Reload** on the extension card, then refresh the GLKVM tab.
- **Syntax check before reload:** `node --check content.js && node --check bridge.js && node --check background.js && node --check popup.js` and `python3 -c "import json;json.load(open('manifest.json'))"`.
- **Regenerate icons** from the source SVG: `for s in 16 32 48 128; do rsvg-convert -w $s -h $s icons/icon.svg -o icons/icon-$s.png; done` (requires `rsvg-convert`, e.g. `brew install librsvg`). The monotone icons (`icons/icon-mono-*.png`, the toolbar default for non-GLKVM tabs) are grayscale derivatives of the color PNGs: `for s in 16 32 48 128; do magick icons/icon-$s.png -colorspace Gray icons/icon-mono-$s.png; done`.
- **Regenerate the popup screenshot** (`assets/popup.png`, used in the README) whenever `popup.html` changes: `python3 scripts/capture-popup.py`. It launches its own throwaway headless Chrome, forces every toggle on (file:// has no `chrome.storage`, so toggles render off otherwise), and captures the popup body at 2x. Set `CHROME=/path/to/chrome` if it can't find the binary.

## Architecture: the two-world split

This is the central design constraint. The media hooks must run in the page's **MAIN world** at `document_start` (before the SPA opens WebRTC), but MAIN-world scripts have **no `chrome.*` access**. So there are two content scripts, a popup, and a service worker:

- **`content.js` (MAIN world, `document_start`)** — all page logic: wraps `getUserMedia` and the `RTCPeerConnection` constructor, injects the bottom-bar controls, computes data totals, PiP, toolbar tweaks. Cannot read `chrome.storage`.
- **`bridge.js` (isolated world, `document_start`)** — reads settings from `chrome.storage.sync` and mirrors them into a `data-glkvm-cfg` attribute on `<html>`. `content.js` reads that attribute via `cfg()`. This is the only channel between the two worlds. Also pings `background.js` once on load so the toolbar icon lights up.
- **`background.js` (service worker)** — toolbar-icon state only. Sets a per-tab **color** icon when `bridge.js` pings (the extension has effect there); a tab starting to load drops back to the **monotone** default. No tab-URL reading, so no `tabs` permission needed.
- **`popup.html` / `popup.js`** — the `action.default_popup` settings UI; writes toggles to `chrome.storage.sync`. Clicking the toolbar icon opens it.

Settings flow: **popup → `chrome.storage.sync` → `bridge.js` → `data-glkvm-cfg` attribute → `content.js`**.

## Critical, non-obvious details

- **Wrap the `RTCPeerConnection` constructor, not `addTrack`.** The KVM video stream is *receive-only*, so the page never calls `addTrack`. Connection tracking (for live mic swap and `getStats()` totals) depends on the constructor wrap. Reverting to an `addTrack` hook silently breaks data totals and live mic switching.
- **Load-time actions wait for `cfgReady()`.** `autoCollapse` / `autoSpeaker` / `autoMic` only fire once `data-glkvm-cfg` exists, so a saved "off" preference isn't overridden by defaults firing before the bridge mirrors storage.
- **The UI is re-injected via `MutationObserver`.** The status bar is Vue-rendered and re-mounts; `tryInject()` re-adds the chevrons/PiP/stats when they vanish.
- **Two separate stores.** Device selections (speaker/mic IDs) live in the page's `localStorage` (origin-specific). Feature toggles live in `chrome.storage.sync`. Don't merge them.
- **Settings defaults are duplicated** in `content.js` (`CFG_DEFAULTS`), `bridge.js` (`DEFAULTS`), and `popup.js` (`DEFAULTS`). Keep all three in sync when adding a toggle.
- **`setupFullscreen()` intercepts GLKVM's own handlers in the capture phase.** For `showBarFullscreen`, two capture-phase listeners are registered: one swallows `fullscreenchange` before GLKVM's bubble-phase handler can unmount the chrome, and one intercepts fullscreen-button clicks and calls `requestFullscreen` / `exitFullscreen` directly. Adding any other fullscreen toggle logic must account for these listeners already being in place.
- **Fullscreen auto-hide is attribute-driven.** `data-kvm-fs` / `data-kvm-top` / `data-kvm-bottom` on `<html>` drive the CSS in `injectCSS()`; the bars stay mounted and become fixed overlays. They hide when the pointer returns to `.kvm-page` (the video area, letterbox included).
- **GLKVM sizes `#stream-window` with inline `!important` width/height** that reserve room for the bars. In fullscreen we override with `min-width`/`min-height` from `--kvm-ar`, keeping the exact video aspect.
- **The jiggler button calls kvmd's HID API** (`api/hid`, `api/hid/set_params?jiggler=…`) with the web UI's session cookie, then saves `mouse_jiggle` through the SPA's `serverStorage` Pinia store, because the SPA re-applies that preference on every load. `kvm/jiggler/` holds the separate device-side patch.
- **Keyboard Lock API requires fullscreen + secure context.** `navigator.keyboard.lock()` is called on every `fullscreenchange` (both enter and exit paths) — it's a no-op until fullscreen is active. `Cmd+Q` and `Cmd+Tab` cannot be captured regardless of the lock list.
- **The color toolbar icon depends on event ordering.** `background.js` resets a tab to the monotone icon on `tabs.onUpdated` `status: "loading"`, then `bridge.js` re-colors it via a message. This works because the `loading` event precedes `document_start` content scripts. The trade-off of this messaging design (vs. matching tab URLs) is that it needs no `tabs` permission — but a GLKVM tab already open when the extension reloads stays monotone until refreshed, since `bridge.js` only pings on page load.

## Coupling to the GLKVM SPA (fragile by nature)

`content.js` targets specific SPA internals that can change on a GLKVM firmware update. When the UI breaks, re-inspect these against the live page:

- `.kvm-video-info` (bottom status bar), `.frame-text` (bitrate text, anchor for data totals)
- `.volume-icon` + sprite `#gl-kvm-sound-full` / `#gl-kvm-sound-off` (speaker toggle/state)
- `.mic-status-icon` + `#gl-kvm-mic` / `#gl-kvm-mic-off` (mic toggle/state)
- `.header-box` / `.header-collapsed` and `#gl-kvm-collapse`, `.un-collapse-triangle-collapsed` (toolbar collapse/expand)
- `#stream-video` (the WebRTC `<video>`), `#stream-box` (PiP overlay mount)
- Fullscreen button: detected heuristically by a `cursor:pointer` walk-up + icon symbol matching `/fullscreen/i` (no stable class selector — if the icon symbol changes, `isFullscreenButtonClick` breaks silently)

Icons are flipped by sprite symbol (`<use xlink:href>`), so detect on/off state by the symbol name, and match controls by symbol *prefix* where the symbol changes with state.

## Releasing

The version lives in two places that must stay in sync: `manifest.json` `version` and the `.version` chip in `popup.html`. To cut a release:

1. Bump `version` in `manifest.json` **and** the `v…` chip in `popup.html`.
2. Regenerate `assets/popup.png` if the popup changed (see above).
3. Run `/ship` (polish → docs-revise → one commit), then push.
4. `gh release create vX.Y.Z --title vX.Y.Z --notes "<user-facing changes>"`.

## Host matching

`manifest.json` `matches` is deliberately generic (`glkvm.local`, `*.ts.net`, `*.glkvm.com`) — **never commit personal hosts** (specific Tailscale IDs, LAN IPs). Users add their own host locally per the README.
