TCD_MAIN_LOGO = b"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128" width="128" height="128">
  <defs>
    <linearGradient id="pcPlateDark" x1="0" y1="0" x2="0" y2="128" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#343742"/>
      <stop offset="100%" stop-color="#1E2027"/>
    </linearGradient>
    <linearGradient id="pcTraySolid" x1="0" y1="82" x2="0" y2="106" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#A6ABB9"/>
      <stop offset="100%" stop-color="#7D8290"/>
    </linearGradient>
  </defs>
  <rect width="128" height="128" rx="28" fill="url(#pcPlateDark)"/>
  <rect x="0.5" y="0.5" width="127" height="127" rx="27.5" fill="none" stroke="#454957" stroke-width="1"/>
  <g transform="translate(0 1.5)">
    <path d="M24 82 L24 98 A 8 8 0 0 0 32 106 L96 106 A 8 8 0 0 0 104 98 L104 82" fill="none" stroke="url(#pcTraySolid)" stroke-width="14" stroke-linecap="round" stroke-linejoin="round"/>
    <path d="M64 20 L64 42" stroke="#FF3E3E" stroke-width="16" stroke-linecap="round"/>
    <path d="M64 42 L64 64" stroke="#00A2E8" stroke-width="16" stroke-linecap="round"/>
    <path d="M64 64 L64 78" stroke="#C4A1FF" stroke-width="16" stroke-linecap="round"/>
    <path d="M38 64 L64 90 L90 64" fill="none" stroke="#C4A1FF" stroke-width="16" stroke-linecap="round" stroke-linejoin="round"/>
  </g>
</svg>"""

TCD_MAIN_LOGO_APPLE = b"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 128 128" width="128" height="128">
  <defs>
    <filter id="sharedForegroundShadow" x="-30%" y="-40%" width="160%" height="250%">
      <feDropShadow dx="0" dy="1.5" stdDeviation="1.5" flood-color="#000000" flood-opacity="0.35"/>
      <feDropShadow dx="0" dy="5" stdDeviation="3.5" flood-color="#000000" flood-opacity="0.4"/>
      <feDropShadow dx="0" dy="10" stdDeviation="8" flood-color="#000000" flood-opacity="0.25"/>
    </filter>

    <radialGradient id="glassBody" cx="50%" cy="10%" r="90%">
      <stop offset="0%" stop-color="#474A58"/>
      <stop offset="45%" stop-color="#282933"/>
      <stop offset="100%" stop-color="#14151B"/>
    </radialGradient>

    <linearGradient id="glassBorder" x1="64" y1="0" x2="64" y2="128" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#FFFFFF" stop-opacity="0.4"/>
      <stop offset="30%" stop-color="#FFFFFF" stop-opacity="0.12"/>
      <stop offset="80%" stop-color="#000000" stop-opacity="0.35"/>
      <stop offset="100%" stop-color="#FFFFFF" stop-opacity="0.08"/>
    </linearGradient>

    <linearGradient id="glassRed" x1="64" y1="12" x2="64" y2="44" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#FFAEAE"/>
      <stop offset="25%" stop-color="#FF3848"/>
      <stop offset="80%" stop-color="#D91624"/>
      <stop offset="100%" stop-color="#B8101E"/>
    </linearGradient>

    <linearGradient id="glassBlue" x1="64" y1="38" x2="64" y2="66" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#1AC8FF"/>
      <stop offset="20%" stop-color="#00A2F0"/>
      <stop offset="75%" stop-color="#006CD0"/>
      <stop offset="100%" stop-color="#004DA8"/>
    </linearGradient>

    <linearGradient id="glassPurple" x1="64" y1="58" x2="64" y2="96" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#CFACFF"/>
      <stop offset="25%" stop-color="#B37DFF"/>
      <stop offset="70%" stop-color="#8035DE"/>
      <stop offset="100%" stop-color="#4F1199"/>
    </linearGradient>

    <linearGradient id="glassTray" x1="64" y1="74" x2="64" y2="110" gradientUnits="userSpaceOnUse">
      <stop offset="0%" stop-color="#FFFFFF" stop-opacity="0.95"/>
      <stop offset="20%" stop-color="#EDF2FB" stop-opacity="0.8"/>
      <stop offset="65%" stop-color="#CBD3E6" stop-opacity="0.6"/>
      <stop offset="100%" stop-color="#9CA5BC" stop-opacity="0.5"/>
    </linearGradient>
  </defs>

  <rect width="128" height="128" rx="28" fill="url(#glassBody)"/>
  <rect x="0.5" y="0.5" width="127" height="127" rx="27.5" fill="none" stroke="url(#glassBorder)" stroke-width="1"/>

  <g filter="url(#sharedForegroundShadow)" transform="translate(0 1.5)">
    <path d="M24 82 L24 98 A 8 8 0 0 0 32 106 L96 106 A 8 8 0 0 0 104 98 L104 82"
          fill="none"
          stroke="url(#glassTray)"
          stroke-width="14"
          stroke-linecap="round"
          stroke-linejoin="round"/>
    <path d="M64 20 L64 42" stroke="url(#glassRed)" stroke-width="16" stroke-linecap="round"/>
    <path d="M64 42 L64 64" stroke="url(#glassBlue)" stroke-width="16" stroke-linecap="round"/>
    <path d="M64 64 L64 86" stroke="url(#glassPurple)" stroke-width="16" stroke-linecap="round"/>
    <path d="M38 64 L64 90 L90 64" fill="none" stroke="url(#glassPurple)" stroke-width="16" stroke-linecap="round" stroke-linejoin="round"/>
  </g>
</svg>"""

VOL_MUTE_SVG = b"""<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg"><path fill="currentColor" d="M16.5 12c0-1.77-1.02-3.29-2.5-4.03v2.21l2.45 2.45c.03-.2.05-.41.05-.63zm2.5 0c0 .94-.2 1.82-.54 2.64l1.51 1.51C20.63 14.91 21 13.5 21 12c0-4.28-2.99-7.86-7-8.77v2.06c2.89.86 5 3.54 5 6.71zM4.27 3L3 4.27 7.73 9H3v6h4l5 5v-6.73l4.25 4.25c-.67.52-1.42.93-2.25 1.18v2.06c1.38-.31 2.63-.95 3.69-1.81L19.73 21 21 19.73l-9-9L4.27 3zM12 4L9.91 6.09 12 8.18V4z"/></svg>"""
VOL_LOW_SVG = b"""<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg"><path fill="currentColor" d="M3 9v6h4l5 5V4L7 9H3zm13.5 3c0-1.77-1.02-3.29-2.5-4.03v8.05c1.48-.73 2.5-2.25 2.5-4.02z"/></svg>"""
VOL_HIGH_SVG = b"""<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg"><path fill="currentColor" d="M3 9v6h4l5 5V4L7 9H3zm13.5 3c0-1.77-1.02-3.29-2.5-4.03v8.05c1.48-.73 2.5-2.25 2.5-4.02zM14 3.23v2.06c2.89.86 5 3.54 5 6.71s-2.11 5.85-5 6.71v2.06c4.01-.91 7-4.49 7-8.77s-2.99-7.86-7-8.77z"/></svg>"""
CHECK_SVG = b"""<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg"><path fill="currentColor" d="M9 16.17L4.83 12l-1.42 1.41L9 19 21 7l-1.41-1.41z"/></svg>"""
CROSS_SVG = b"""<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg"><path fill="currentColor" d="M19 6.41L17.59 5 12 10.59 6.41 5 5 6.41 10.59 12 5 17.59 6.41 19 12 13.41 17.59 19 19 17.59 13.41 12z"/></svg>"""
TILDE_SVG = b"""<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg"><path fill="none" stroke="currentColor" stroke-width="2.6" stroke-linecap="round" stroke-linejoin="round" d="M3 14.5c1.5-3 3-4.5 4.7-4.5 2.800 0 5.8 4 8.600 4 1.7 0 3.200-1.500 4.7-4.500"/></svg>"""
RESTART_SVG = b"""<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg"><path fill="currentColor" d="M17.65 6.35C16.2 4.9 14.21 4 12 4c-4.42 0-7.99 3.58-7.99 8s3.57 8 7.99 8c3.73 0 6.84-2.55 7.73-6h-2.08c-.82 2.33-3.04 4-5.65 4-3.31 0-6-2.69-6-6s2.69-6 6-6c1.66 0 3.14.69 4.22 1.78L13 11h7V4l-2.35 2.35z"/></svg>"""
WARNING_SVG = b"""<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg"><path fill="#F5A623" d="M10.29 3.86L1.82 18a2 2 0 0 0 1.71 3h16.94a2 2 0 0 0 1.71-3L13.71 3.86a2 2 0 0 0-3.42 0z"/><rect x="11" y="9" width="2" height="6" rx="1" fill="#1E1E24"/><circle cx="12" cy="17.5" r="1.2" fill="#1E1E24"/></svg>"""
SUCCESS_SVG = b"""<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg"><circle cx="12" cy="12" r="10" fill="#2ECC71"/><path fill="none" stroke="#FFFFFF" stroke-width="2.4" stroke-linecap="round" stroke-linejoin="round" d="M7.5 12.5l3 3 6-6.5"/></svg>"""
ERROR_SVG = b"""<svg viewBox="0 0 24 24" xmlns="http://www.w3.org/2000/svg"><circle cx="12" cy="12" r="10" fill="#EF5350"/><path fill="none" stroke="#FFFFFF" stroke-width="2.4" stroke-linecap="round" d="M8.5 8.5l7 7M15.5 8.5l-7 7"/></svg>"""
NX_LOGO_SVG = b"""<svg height="2415" viewBox="14.671 16.966 181.872 178.469" width="2500" xmlns="http://www.w3.org/2000/svg"><path d="m144.147 16.967-8.563.07h-14.688v178.398h30.538c24.76 0 44.996-20.743 45.095-45.482h.002v-.143-79.88h.012v-7.3c0-24.82-20.277-45.664-45.097-45.664zm-84.367 0c-24.759 0-44.995 20.743-45.095 45.482h-.002v80.022h-.012v7.3c0 24.82 20.278 45.664 45.098 45.664h42.203v-178.399h-34.893v-.069zm.568 14.74v.018h6.73v23.851-23.851h20.206v149.022h-20.217v-38.275 38.275h-6.212c-23.388-2.136-30.537-15.791-31.484-34.477v-3.798h37.696l-37.696-.001v-72.539h13.647a16.82 16.82 0 0 0 -.04.784 16.82 16.82 0 0 0 16.82 16.82 16.82 16.82 0 0 0 16.82-16.82 16.82 16.82 0 0 0 -9.54-15.14 16.82 16.82 0 0 0 -7.28-1.68 16.82 16.82 0 0 0 -16.78 16.035h-13.648v-3.528c.885-18.684 7.893-32.394 30.977-34.696zm96.065 65.441c10.052 0 18.072 8.02 18.072 18.073s-8.02 18.072-18.072 18.072-18.072-8.02-18.072-18.072 8.02-18.073 18.072-18.073z" fill="#ff0001"/></svg>"""

CTR_LOGO_BLACK_SVG = b"""<svg width="800px" height="800px" viewBox="-3 -3 38 38" xmlns="http://www.w3.org/2000/svg"><rect x="-3" y="-3" width="38" height="38" rx="5" ry="5" fill="#333333"/><path fill="#FFFFFF" d="M23.536 22.172c0 0.525 0.428 0.953 0.948 0.953 0.527 0 0.953-0.428 0.953-0.953 0-0.521-0.427-0.948-0.953-0.948-0.52 0-0.948 0.427-0.948 0.948zM10.937 27.823h10.099c0.401 0 0.699-0.296 0.724-0.697v-6.901c-0.025-0.375-0.348-0.697-0.724-0.677h-10.099c-0.391 0-0.713 0.313-0.724 0.704v6.875c0 0.401 0.323 0.697 0.724 0.697zM28.339 23.125c0.536 0 0.973-0.437 0.973-0.975 0-0.864-1.047-1.301-1.661-0.687-0.615 0.609-0.181 1.661 0.688 1.661zM26.416 23.099c-0.541-0.020-0.989 0.412-0.989 0.953 0 0.536 0.448 0.969 0.989 0.948 1.22-0.047 1.22-1.855 0-1.901zM25.464 20.251c0 0.525 0.427 0.947 0.948 0.947 0.525 0 0.952-0.421 0.952-0.947 0-0.527-0.427-0.948-0.952-0.948-0.521 0-0.948 0.421-0.948 0.948zM3.385 22.151c0 1.213 0.984 2.199 2.203 2.199 1.215 0 2.199-0.985 2.199-2.199 0-2.937-4.401-2.937-4.401 0zM28.364 0h-24.728c-2.005-0.005-3.641 1.62-3.652 3.625v24.724c0.027 2.025 1.652 3.651 3.652 3.651h24.703c2.011 0 3.651-1.615 3.677-3.625v-24.724c-0.027-2.025-1.652-3.651-3.652-3.651zM30.912 28.375c-0.005 1.407-1.141 2.543-2.548 2.547h-24.728c-1.407-0.004-2.543-1.14-2.548-2.547v-11.276h29.824zM30.912 15.448h-29.824v-11.797c0.005-1.405 1.141-2.547 2.548-2.552h24.728c1.396 0 2.548 1.152 2.548 2.552v11.797zM23.213 4.151h-14.5c-0.401 0-0.729 0.349-0.729 0.751v7.296c0 0.401 0.303 0.756 0.729 0.756h14.5c0.407-0.005 0.735-0.344 0.724-0.756v-7.323c0-0.401-0.323-0.724-0.724-0.724z"/></svg>"""
CTR_LOGO_WHITE_SVG = b"""<svg width="800px" height="800px" viewBox="-3 -3 38 38" xmlns="http://www.w3.org/2000/svg"><path fill="#FFFFFF" d="M23.536 22.172c0 0.525 0.428 0.953 0.948 0.953 0.527 0 0.953-0.428 0.953-0.953 0-0.521-0.427-0.948-0.953-0.948-0.52 0-0.948 0.427-0.948 0.948zM10.937 27.823h10.099c0.401 0 0.699-0.296 0.724-0.697v-6.901c-0.025-0.375-0.348-0.697-0.724-0.677h-10.099c-0.391 0-0.713 0.313-0.724 0.704v6.875c0 0.401 0.323 0.697 0.724 0.697zM28.339 23.125c0.536 0 0.973-0.437 0.973-0.975 0-0.864-1.047-1.301-1.661-0.687-0.615 0.609-0.181 1.661 0.688 1.661zM26.416 23.099c-0.541-0.020-0.989 0.412-0.989 0.953 0 0.536 0.448 0.969 0.989 0.948 1.22-0.047 1.22-1.855 0-1.901zM25.464 20.251c0 0.525 0.427 0.947 0.948 0.947 0.525 0 0.952-0.421 0.952-0.947 0-0.527-0.427-0.948-0.952-0.948-0.521 0-0.948 0.421-0.948 0.948zM3.385 22.151c0 1.213 0.984 2.199 2.203 2.199 1.215 0 2.199-0.985 2.199-2.199 0-2.937-4.401-2.937-4.401 0zM28.364 0h-24.728c-2.005-0.005-3.641 1.62-3.652 3.625v24.724c0.027 2.025 1.652 3.651 3.652 3.651h24.703c2.011 0 3.651-1.615 3.677-3.625v-24.724c-0.027-2.025-1.652-3.651-3.652-3.651zM30.912 28.375c-0.005 1.407-1.141 2.543-2.548 2.547h-24.728c-1.407-0.004-2.543-1.14-2.548-2.547v-11.276h29.824zM30.912 15.448h-29.824v-11.797c0.005-1.405 1.141-2.547 2.548-2.552h24.728c1.396 0 2.548 1.152 2.548 2.552v11.797zM23.213 4.151h-14.5c-0.401 0-0.729 0.349-0.729 0.751v7.296c0 0.401 0.303 0.756 0.729 0.756h14.5c0.407-0.005 0.735-0.344 0.724-0.756v-7.323c0-0.401-0.323-0.724-0.724-0.724z"/></svg>"""
CTR_LOGO_CLEAN_SVG = b"""<svg width="800px" height="800px" viewBox="-3 -3 38 38" xmlns="http://www.w3.org/2000/svg"><path fill="#333333" d="M23.536 22.172c0 0.525 0.428 0.953 0.948 0.953 0.527 0 0.953-0.428 0.953-0.953 0-0.521-0.427-0.948-0.953-0.948-0.52 0-0.948 0.427-0.948 0.948zM10.937 27.823h10.099c0.401 0 0.699-0.296 0.724-0.697v-6.901c-0.025-0.375-0.348-0.697-0.724-0.677h-10.099c-0.391 0-0.713 0.313-0.724 0.704v6.875c0 0.401 0.323 0.697 0.724 0.697zM28.339 23.125c0.536 0 0.973-0.437 0.973-0.975 0-0.864-1.047-1.301-1.661-0.687-0.615 0.609-0.181 1.661 0.688 1.661zM26.416 23.099c-0.541-0.020-0.989 0.412-0.989 0.953 0 0.536 0.448 0.969 0.989 0.948 1.22-0.047 1.22-1.855 0-1.901zM25.464 20.251c0 0.525 0.427 0.947 0.948 0.947 0.525 0 0.952-0.421 0.952-0.947 0-0.527-0.427-0.948-0.952-0.948-0.521 0-0.948 0.421-0.948 0.948zM3.385 22.151c0 1.213 0.984 2.199 2.203 2.199 1.215 0 2.199-0.985 2.199-2.199 0-2.937-4.401-2.937-4.401 0zM28.364 0h-24.728c-2.005-0.005-3.641 1.62-3.652 3.625v24.724c0.027 2.025 1.652 3.651 3.652 3.651h24.703c2.011 0 3.651-1.615 3.677-3.625v-24.724c-0.027-2.025-1.652-3.651-3.652-3.651zM30.912 28.375c-0.005 1.407-1.141 2.543-2.548 2.547h-24.728c-1.407-0.004-2.543-1.14-2.548-2.547v-11.276h29.824zM30.912 15.448h-29.824v-11.797c0.005-1.405 1.141-2.547 2.548-2.552h24.728c1.396 0 2.548 1.152 2.548 2.552v11.797zM23.213 4.151h-14.5c-0.401 0-0.729 0.349-0.729 0.751v7.296c0 0.401 0.303 0.756 0.729 0.756h14.5c0.407-0.005 0.735-0.344 0.724-0.756v-7.323c0-0.401-0.323-0.724-0.724-0.724z"/></svg>"""

CAFE_LOGO_SVG = b"""<svg fill="#009AC7" width="800px" height="800px" viewBox="0 0 24 24" role="img" xmlns="http://www.w3.org/2000/svg"><title>Wii U GamePad</title><path d="M22.5,7v10c0,1.35-1.1,2.5-2.5,2.5H4c-1.35,0-2.5-1.1-2.5-2.5V7c0-1.35,1.1-2.5,2.5-2.5h3l0,6.8c0,2.65,2,5,4.65,5.15C14.55,16.7,17,14.35,17,11.5V4.5h3C21.4,4.5,22.5,5.6,22.5,7z"/><path d="M12,14c1.4,0,2.5-1.1,2.5-2.5V4.5H9.5v7C9.5,12.9,10.6,14,12,14z"/></svg>"""

_CACHED_APP_ICON = None


MACOS_ICON_SCALE = 824.0 / 1024.0


def get_application_icon():
    global _CACHED_APP_ICON
    if _CACHED_APP_ICON is not None and not _CACHED_APP_ICON.isNull():
        return _CACHED_APP_ICON

    from PyQt6.QtGui import QIcon, QPixmap, QPainter
    from PyQt6.QtCore import QByteArray, QRectF, Qt
    from pathlib import Path
    import sys

    icon = QIcon()

    if sys.platform == "darwin":
        try:
            from PyQt6.QtSvg import QSvgRenderer
            renderer = QSvgRenderer(QByteArray(TCD_MAIN_LOGO_APPLE))
            if renderer.isValid():
                for sz in (16, 32, 64, 128, 256, 512, 1024):
                    pm = QPixmap(sz, sz)
                    pm.fill(Qt.GlobalColor.transparent)
                    p = QPainter(pm)
                    p.setRenderHint(QPainter.RenderHint.Antialiasing)
                    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                    body = sz * MACOS_ICON_SCALE
                    offset = (sz - body) / 2.0
                    renderer.render(p, QRectF(offset, offset, body, body))
                    p.end()
                    icon.addPixmap(pm)
        except Exception:
            pass
        if not icon.isNull():
            _CACHED_APP_ICON = icon
            return _CACHED_APP_ICON

    base_dirs = []
    if getattr(sys, "frozen", False):
        if hasattr(sys, "_MEIPASS"):
            base_dirs.append(Path(sys._MEIPASS))
        exe_dir = Path(sys.executable).resolve().parent
        base_dirs.append(exe_dir)
        base_dirs.append(exe_dir / "_internal")

    curr = Path(__file__).resolve().parent
    base_dirs.append(curr)
    base_dirs.append(curr.parent)
    base_dirs.append(Path.cwd())

    ico_found = None
    png_found = None

    for b in base_dirs:
        for sub in (Path("icons"), Path("")):
            cand_ico = b / sub / "TriCoreDownloader.ico"
            if not ico_found and cand_ico.is_file():
                ico_found = cand_ico
            cand_png = b / sub / "TriCoreDownloader.png"
            if not png_found and cand_png.is_file():
                png_found = cand_png

    if ico_found:
        icon = QIcon(str(ico_found))
    elif png_found:
        pm_png = QPixmap(str(png_found))
        if not pm_png.isNull():
            icon.addPixmap(pm_png)

    if icon.isNull() or not icon.availableSizes():
        try:
            from PyQt6.QtSvg import QSvgRenderer
            from PyQt6.QtCore import QByteArray, QRectF, Qt
            from PyQt6.QtGui import QPainter
            renderer = QSvgRenderer(QByteArray(TCD_MAIN_LOGO))
            if renderer.isValid():
                for sz in (16, 24, 32, 48, 64, 128, 256, 512, 1024):
                    pm = QPixmap(sz, sz)
                    pm.fill(Qt.GlobalColor.transparent)
                    p = QPainter(pm)
                    p.setRenderHint(QPainter.RenderHint.Antialiasing)
                    p.setRenderHint(QPainter.RenderHint.SmoothPixmapTransform)
                    renderer.render(p, QRectF(0, 0, sz, sz))
                    p.end()
                    icon.addPixmap(pm)
        except Exception:
            pass

    if icon.isNull():
        pm = QPixmap()
        pm.loadFromData(QByteArray(TCD_MAIN_LOGO))
        icon = QIcon(pm)

    _CACHED_APP_ICON = icon
    return _CACHED_APP_ICON
