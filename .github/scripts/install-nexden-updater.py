#!/usr/bin/env python3
"""Inject the private updater into a reviewed Android or desktop Nightly."""
import base64
import os
from pathlib import Path
import sys

def replace_once(path, old, new):
    p = Path(path)
    s = p.read_text()
    if s.count(old) != 1:
        raise SystemExit(f"Updater integration anchor changed: {path}")
    p.write_text(s.replace(old, new, 1))

token = os.environ["NEXDEN_READ_TOKEN"]
if not token or any(c not in "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_" for c in token):
    raise SystemExit("Missing or invalid NexDen read token")
encoded = base64.b64encode(token.encode()).decode()
build = int(os.environ["GITHUB_RUN_NUMBER"])
platform = sys.argv[1]
here = Path(__file__).parent
def source(name):
    return (here / name).read_text().replace("@TOKEN@", encoded).replace("@BUILD@", str(build))

if platform == "android":
    base = Path("src/android/app/src/main")
    (base / "java/org/yuzu/yuzu_emu/utils/NexDenUpdater.kt").write_text(source("NexDenUpdater.kt"))
    fragment = base / "java/org/yuzu/yuzu_emu/fragments/HomeSettingsFragment.kt"
    anchor = "val optionsList: MutableList<HomeSetting> = mutableListOf<HomeSetting>().apply {"
    replace_once(fragment, anchor, anchor + '''
            add(
                HomeSetting(
                    R.string.nexden_check_updates,
                    R.string.nexden_check_updates_description,
                    R.drawable.ic_install,
                    { org.yuzu.yuzu_emu.utils.NexDenUpdater.check(requireActivity()) }
                )
            )
''')
    (base / "res/values/nexden_updater.xml").write_text('''<?xml version="1.0" encoding="utf-8"?>
<resources>
    <string name="nexden_check_updates">Check for updates</string>
    <string name="nexden_check_updates_description">Download the latest private NexDen Nightly</string>
</resources>
''')
elif platform == "desktop":
    Path("src/yuzu/nexden_updater.h").write_text(source("nexden_updater.h"))
    replace_once("src/yuzu/main_window.cpp", '#include "main_window.h"', '#include "main_window.h"\n#include "nexden_updater.h"')
    replace_once("src/yuzu/main_window.cpp", "    ConnectMenuEvents();\n    ConnectWidgetEvents();", '''    ConnectMenuEvents();
    ConnectWidgetEvents();
    auto* nexden_update_menu = menuBar()->addMenu(tr("Updates"));
    auto* nexden_update_action = nexden_update_menu->addAction(tr("Check for NexDen updates"));
    connect(nexden_update_action, &QAction::triggered, this, [this] {
        if (emulation_running) {
            QMessageBox::information(this, tr("NexDen updates"), tr("Stop emulation before updating."));
            return;
        }
        NexDenUpdater::check(this);
    });''')
    replace_once("src/yuzu/CMakeLists.txt", "target_link_libraries(yuzu PRIVATE Boost::headers Qt6::Widgets Qt6::Charts Qt6::Concurrent)", "find_package(Qt6 REQUIRED COMPONENTS Network)\ntarget_link_libraries(yuzu PRIVATE Boost::headers Qt6::Widgets Qt6::Charts Qt6::Concurrent Qt6::Network)")
else:
    raise SystemExit("Unknown updater platform")
