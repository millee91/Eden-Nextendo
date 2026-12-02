#!/usr/bin/env python3
"""Apply the explicitly gated Cloud Saves pilot after the reviewed per-platform port."""
import pathlib
import sys
ROOT = pathlib.Path(".")
PLATFORM = sys.argv[1]
if PLATFORM not in ("android", "desktop"):
    raise SystemExit("Expected android or desktop")
HERE = pathlib.Path(__file__).parent

def edit(path, replacements):
    p = ROOT / path
    text = p.read_text()
    for old, new in replacements:
        if text.count(old) != 1:
            raise SystemExit(f"Cloud pilot source anchor changed: {path}: {old[:90]!r}")
        text = text.replace(old, new, 1)
    p.write_text(text)

api = "src/web_service/nextendo_api.cpp"
edit(api, [
    ('#include <filesystem>\n', '#include <filesystem>\n#include <cstdint>\n#include <fstream>\n#include <set>\n#include <stdexcept>\n'),
    ('constexpr const char* CanonicalUrl = "https://nextendo.network";',
     'constexpr const char* CanonicalUrl = "https://nextendo.network";\nconstexpr const char* NexDenCloudUrl = "https://boulevarden2.duckdns.org:8443";'),
    ('bool RefreshAccessToken(bool* definitive_reject = nullptr) {',
     'bool RefreshAccessToken(bool* definitive_reject = nullptr, bool for_cloud = false) {'),
    ('    httplib::Client client{BaseUrl()};\n    client.set_connection_timeout(TimeoutSeconds);\n    client.set_read_timeout(TimeoutSeconds);\n    client.set_follow_location(false);\n    ApplyCaCertPath(client);\n    const httplib::Params form{',
     '    httplib::Client client{for_cloud ? NexDenCloudUrl : BaseUrl()};\n    client.set_connection_timeout(TimeoutSeconds);\n    client.set_read_timeout(TimeoutSeconds);\n    client.set_follow_location(false);\n    const bool have_ca = ApplyCaCertPath(client);\n    if (for_cloud && !have_ca) return false;\n    const httplib::Params form{'),
    ('    const auto result = client.Post("/api/oauth/token", form);\n    if (!result) {\n        LOG_WARNING(WebService, "RefreshAccessToken: no response (network)");',
     '    const auto result = client.Post(for_cloud ? "/v1/auth/token" : "/api/oauth/token", form);\n    if (!result) {\n        LOG_WARNING(WebService, "RefreshAccessToken: no response (network)");'),
    ('std::map<std::string, int> GetOnlineCounts() {',
     (HERE / 'nexden-cloud-save.inc').read_text() + '\nstd::map<std::string, int> GetOnlineCounts() {'),
])
edit("src/web_service/nextendo_api.h", [
    ('#include <functional>\n', '#include <functional>\n#include <filesystem>\n'),
    ('struct Profile {', 'std::string CloudSaveDirectory(const std::string& title, const std::filesystem::path& dir,\n                               bool restore, const std::function<bool()>& game_stopped);\n\nstruct Profile {'),
])
if PLATFORM == "android":
    native = "src/android/app/src/main/jni/native.cpp"
    edit(native, [
        ('#include "common/android/android_common.h"', '#include <format>\n#include "common/android/android_common.h"'),
        ('jstring Java_org_yuzu_yuzu_1emu_NativeLibrary_getSavePath(JNIEnv* env, jobject jobj,',
         '''jstring Java_org_yuzu_yuzu_1emu_NativeLibrary_nexdenCloudSave(JNIEnv* env, jobject jobj,
                                                                  jstring jprogramId, jstring jdir,
                                                                  jboolean restore) {
#ifdef ENABLE_WEB_SERVICE
    const auto id = EmulationSession::GetProgramId(env, jprogramId);
    if (!id)
        return Common::Android::ToJString(env, "Invalid title");
    const auto dir = Common::Android::GetJString(env, jdir);
    const auto result = WebService::NextendoApi::CloudSaveDirectory(
        std::format("{:016X}", id), std::filesystem::path{dir}, restore == JNI_TRUE,
        [] { return !EmulationSession::GetInstance().IsRunning(); });
    return Common::Android::ToJString(env, result);
#else
    return Common::Android::ToJString(env, "Cloud Saves unavailable");
#endif
}

jstring Java_org_yuzu_yuzu_1emu_NativeLibrary_getSavePath(JNIEnv* env, jobject jobj,'''),
    ])
    base = "src/android/app/src/main/java/org/yuzu/yuzu_emu/"
    edit(base + "NativeLibrary.kt", [
        ('    external fun getSavePath(programId: String): String',
         '    external fun getSavePath(programId: String): String\n\n    external fun nexdenCloudSave(programId: String, directory: String, restore: Boolean): String'),
    ])
    edit(base + "fragments/GamePropertiesFragment.kt", [
        ('                val saveDirFile = File(args.game.saveDir)',
         '''                add(
                    SubmenuProperty(
                        R.string.nexden_cloud_save,
                        R.string.nexden_cloud_save_description,
                        R.drawable.ic_save,
                        action = { showNexDenCloud() }
                    )
                )

                val saveDirFile = File(args.game.saveDir)'''),
        ('    private val importSaves =',
         '''    private fun showNexDenCloud() {
        if (NativeLibrary.isRunning()) {
            Toast.makeText(requireContext(), R.string.nexden_cloud_stop_game, Toast.LENGTH_LONG).show()
            return
        }
        val choices = arrayOf(
            getString(R.string.nexden_cloud_backup),
            getString(R.string.nexden_cloud_restore)
        )
        com.google.android.material.dialog.MaterialAlertDialogBuilder(requireContext())
            .setTitle(R.string.nexden_cloud_save)
            .setItems(choices) { _, selected ->
                val restore = selected == 1
                com.google.android.material.dialog.MaterialAlertDialogBuilder(requireContext())
                    .setTitle(choices[selected])
                    .setMessage(if (restore) R.string.nexden_cloud_restore_warning else R.string.nexden_cloud_backup_warning)
                    .setNegativeButton(android.R.string.cancel, null)
                    .setPositiveButton(android.R.string.ok) { _, _ ->
                        val id = args.game.programId
                        val path = args.game.saveDir
                        ProgressDialogFragment.newInstance(
                            requireActivity(), R.string.nexden_cloud_working, false
                        ) { _, _ ->
                            withContext(Dispatchers.IO) {
                                NativeLibrary.nexdenCloudSave(id, path, restore)
                            }
                        }.show(parentFragmentManager, ProgressDialogFragment.TAG)
                    }.show()
            }.show()
    }

    private val importSaves ='''),
    ])
    edit("src/android/app/src/main/res/values/strings.xml", [
        ('</resources>', '''    <string name="nexden_cloud_save">NexDen Cloud Saves (test)</string>
    <string name="nexden_cloud_save_description">Back up or restore this game with your Nextendo account</string>
    <string name="nexden_cloud_stop_game">Stop emulation before using Cloud Saves.</string>
    <string name="nexden_cloud_backup">Upload cloud backup</string>
    <string name="nexden_cloud_restore">Restore cloud backup</string>
    <string name="nexden_cloud_backup_warning">This uploads your current local save as the latest cloud version. Previous cloud versions are retained. Ensure this is the save you want to use on other devices.</string>
    <string name="nexden_cloud_restore_warning">This replaces the current local save with the latest cloud version. Your original local directory is preserved as a backup.</string>
    <string name="nexden_cloud_working">NexDen Cloud Saves</string>
</resources>'''),
    ])
else:
    edit("src/yuzu/game/game_list.h", [
        ('enum class GameListOpenTarget {\n    SaveData,\n    ModData,',
         'enum class GameListOpenTarget {\n    SaveData,\n    ModData,\n    CloudBackup,\n    CloudRestore,'),
    ])
    edit("src/yuzu/game/game_list.cpp", [
        ('    QAction* open_save_location = context_menu.addAction(tr("Open Save Data Location"));',
         '''    QAction* open_save_location = context_menu.addAction(tr("Open Save Data Location"));
#ifdef ENABLE_WEB_SERVICE
    auto* cloud_backup = context_menu.addAction(tr("NexDen Cloud: Upload Backup (test)"));
    auto* cloud_restore = context_menu.addAction(tr("NexDen Cloud: Restore Backup (test)"));
    cloud_backup->setVisible(program_id != 0);
    cloud_restore->setVisible(program_id != 0);
    connect(cloud_backup, &QAction::triggered, this, [this, program_id, path]() {
        emit OpenFolderRequested(program_id, GameListOpenTarget::CloudBackup, path);
    });
    connect(cloud_restore, &QAction::triggered, this, [this, program_id, path]() {
        emit OpenFolderRequested(program_id, GameListOpenTarget::CloudRestore, path);
    });
#endif'''),
    ])
    edit("src/yuzu/main_window.cpp", [
        ('    ASSERT_MSG(has_user_save != has_device_save, "Game uses both user and device savedata?");\n\n    switch (target) {\n    case GameListOpenTarget::SaveData: {',
         '''    const bool cloud = target == GameListOpenTarget::CloudBackup ||
                       target == GameListOpenTarget::CloudRestore;
    if (cloud && (emulation_running || !has_user_save || has_device_save)) {
        QMessageBox::warning(this, tr("NexDen Cloud"),
                             tr("Stop emulation. This test supports account saves only."));
        return;
    }
    ASSERT_MSG(has_user_save != has_device_save, "Game uses both user and device savedata?");

    switch (target) {
    case GameListOpenTarget::CloudBackup:
    case GameListOpenTarget::CloudRestore:
    case GameListOpenTarget::SaveData: {'''),
        ('        if (!Common::FS::CreateDirs(path)) {\n            LOG_ERROR(Frontend, "Unable to create the directories for save data");\n        }',
         '''        if (!cloud && !Common::FS::CreateDirs(path)) {
            LOG_ERROR(Frontend, "Unable to create the directories for save data");
        }'''),
        ('    const QString qpath = QString::fromStdString(Common::FS::PathToUTF8String(path));\n    const QDir dir(qpath);',
         '''#ifdef ENABLE_WEB_SERVICE
    if (cloud) {
        const bool restore = target == GameListOpenTarget::CloudRestore;
        const auto message = restore
            ? tr("Restore the latest cloud save? The existing local directory is kept as a backup.")
            : tr("Upload the local save as the latest cloud version? Previous cloud versions are retained.");
        if (QMessageBox::question(this, tr("NexDen Cloud Saves (test)"), message) != QMessageBox::Yes)
            return;
        const auto result = WebService::NextendoApi::CloudSaveDirectory(
            std::format("{:016X}", program_id), path, restore, [this] { return !emulation_running; });
        QMessageBox::information(this, tr("NexDen Cloud Saves (test)"), QString::fromStdString(result));
        return;
    }
#endif
    const QString qpath = QString::fromStdString(Common::FS::PathToUTF8String(path));
    const QDir dir(qpath);'''),
    ])
