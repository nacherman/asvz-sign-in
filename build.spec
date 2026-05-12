# ============================================================
# File:        build.spec
# Version:     0.4.1
# Description: PyInstaller spec for the onedir Windows build.
# Author:      Nils Achermann
# ============================================================

# Build with:  pyinstaller build.spec --noconfirm

block_cipher = None

a = Analysis(
    ["src/asvz_app/main.py"],
    pathex=["src"],
    binaries=[],
    datas=[
        ("src/asvz_app/styles", "asvz_app/styles"),
        ("src/asvz_app/assets", "asvz_app/assets"),
        ("src/asvz_app/vendor/chromedriver", "asvz_app/vendor/chromedriver"),
    ],
    hiddenimports=[
        "tzdata",
        "keyring.backends.Windows",
        "keyring.backends.fail",
        "keyring.util.escape",
        "qfluentwidgets",
        "qfluentwidgets.window",
        "qfluentwidgets.components.widgets",
        "qfluentwidgets.components.widgets.button",
        "qfluentwidgets.components.widgets.line_edit",
        "qfluentwidgets.components.widgets.combo_box",
        "qfluentwidgets.components.widgets.switch_button",
        "qfluentwidgets.components.widgets.info_bar",
        "qfluentwidgets.components.navigation",
        "qasync",
        "selenium",
        "selenium.webdriver",
        "selenium.webdriver.chrome",
        "selenium.webdriver.chrome.webdriver",
        "selenium.webdriver.chrome.service",
        "selenium.webdriver.chrome.options",
        "selenium.webdriver.edge",
        "selenium.webdriver.edge.webdriver",
        "selenium.webdriver.edge.service",
        "selenium.webdriver.edge.options",
        "selenium.webdriver.common",
        "selenium.webdriver.common.by",
        "selenium.webdriver.common.keys",
        "selenium.webdriver.support",
        "selenium.webdriver.support.ui",
        "selenium.webdriver.support.expected_conditions",
        "selenium.webdriver.remote.webdriver",
        "webdriver_manager",
        "webdriver_manager.chrome",
        "webdriver_manager.microsoft",
        "asvz_server",
        "asvz_server.routes.health",
        "asvz_server.routes.users",
        "asvz_server.routes.credentials",
        "asvz_server.routes.subscriptions",
        "asvz_server.routes.lessons",
    ],
    hookspath=[],
    runtime_hooks=[],
    excludes=[],
    cipher=block_cipher,
    noarchive=False,
)

pyz = PYZ(a.pure, a.zipped_data, cipher=block_cipher)

exe = EXE(
    pyz,
    a.scripts,
    [],
    exclude_binaries=True,
    name="ASVZ_SIGN_IN",
    icon="src/asvz_app/assets/icon.ico",
    console=False,
    debug=False,
    bootloader_ignore_signals=False,
    strip=False,
    upx=False,
)

coll = COLLECT(
    exe,
    a.binaries,
    a.zipfiles,
    a.datas,
    name="ASVZ_SIGN_IN",
    strip=False,
    upx=False,
)
