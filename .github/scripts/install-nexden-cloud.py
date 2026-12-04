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
    ('#include <filesystem>\n', '#include <filesystem>\n#include <cstdint>\n#include <ctime>\n#include <fstream>\n#include <set>\n#include <stdexcept>\n'),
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
    ('struct Profile {', 'std::string CloudSaveDirectory(const std::string& title, const std::filesystem::path& dir,\n                               bool restore, const std::function<bool()>& game_stopped, const std::string& historical = {});\nstd::string CloudListVersions(const std::string& title);\nstd::string CloudAutoBegin(const std::string& title, const std::filesystem::path& dir, const std::function<int(const std::string&)>& choose);\nvoid CloudAutoCancel();\nbool CloudAutoHasSession();\nstd::string CloudAutoEnd();\n\nstruct Profile {'),
])
if PLATFORM == "android":
    native = "src/android/app/src/main/jni/native.cpp"
    edit(native, [
        ('jstring Java_org_yuzu_yuzu_1emu_NativeLibrary_getSavePath(JNIEnv* env, jobject jobj,',
         '''jstring Java_org_yuzu_yuzu_1emu_NativeLibrary_nexdenCloudSave(JNIEnv* env, jobject jobj,
                                                                  jstring jprogramId, jstring jdir,
                                                                  jboolean restore, jstring jrevision) {
#ifdef ENABLE_WEB_SERVICE
    const auto id = EmulationSession::GetProgramId(env, jprogramId);
    if (!id)
        return Common::Android::ToJString(env, "Invalid title");
    if (Settings::values.current_user.GetValue() != 0)
        return Common::Android::ToJString(env, "Cloud Saves supports the default local profile only.");
    const auto dir = Common::Android::GetJString(env, jdir);
    const auto revision = Common::Android::GetJString(env, jrevision);
    const auto result = WebService::NextendoApi::CloudSaveDirectory(
        std::format("{:016X}", id), std::filesystem::path{dir}, restore == JNI_TRUE,
        [] { return !EmulationSession::GetInstance().IsRunning(); }, revision);
    return Common::Android::ToJString(env, result);
#else
    return Common::Android::ToJString(env, "Cloud Saves unavailable");
#endif
}

jstring Java_org_yuzu_yuzu_1emu_NativeLibrary_nexdenCloudVersions(JNIEnv* env, jobject, jstring jprogramId) {
#ifdef ENABLE_WEB_SERVICE
    const auto id = EmulationSession::GetProgramId(env, jprogramId);
    if (!id)
        return Common::Android::ToJString(env, R"({"error":"Invalid title"})");
    return Common::Android::ToJString(env,
        WebService::NextendoApi::CloudListVersions(std::format("{:016X}", id)));
#else
    return Common::Android::ToJString(env, R"({"error":"Cloud Saves unavailable"})");
#endif
}

jstring Java_org_yuzu_yuzu_1emu_NativeLibrary_getSavePath(JNIEnv* env, jobject jobj,''' ),
    ])
    base = "src/android/app/src/main/java/org/yuzu/yuzu_emu/"
    edit(base + "NativeLibrary.kt", [
        ('    external fun getSavePath(programId: String): String',
         '    external fun getSavePath(programId: String): String\n\n    external fun nexdenCloudSave(programId: String, directory: String, restore: Boolean, revision: String): String\n    external fun nexdenCloudVersions(programId: String): String'),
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
                if (selected == 1) showNexDenCloudVersions()
                else confirmNexDenCloud(false, "")
            }.show()
    }

    private fun showNexDenCloudVersions() {
        val id = args.game.programId
        viewLifecycleOwner.lifecycleScope.launch {
            val result = runCatching {
                val raw = withContext(Dispatchers.IO) { NativeLibrary.nexdenCloudVersions(id) }
                org.json.JSONTokener(raw).nextValue()
            }.getOrNull()
            if (!isAdded || view == null) return@launch
            if (result !is org.json.JSONArray) {
                val message = (result as? org.json.JSONObject)?.optString("error")
                Toast.makeText(requireContext(), message ?: "Could not read cloud versions", Toast.LENGTH_LONG).show()
                return@launch
            }
            if (result.length() == 0) {
                Toast.makeText(requireContext(), "No cloud backup exists", Toast.LENGTH_LONG).show()
                return@launch
            }
            val entries = (0 until result.length()).map { result.getJSONObject(it) }
            val labels = entries.mapIndexed { index, entry ->
                val date = entry.getString("updated_at")
                val bytes = entry.getLong("size")
                (if (index == 0) "Latest: " else "") + date + " (" + bytes + " bytes)"
            }.toTypedArray()
            com.google.android.material.dialog.MaterialAlertDialogBuilder(requireContext())
                .setTitle("Cloud save versions")
                .setItems(labels) { _, index ->
                    confirmNexDenCloud(true, entries[index].getString("revision"))
                }.setNegativeButton(android.R.string.cancel, null).show()
        }
    }

    private fun confirmNexDenCloud(restore: Boolean, revision: String) {
        if (NativeLibrary.isRunning()) return
        com.google.android.material.dialog.MaterialAlertDialogBuilder(requireContext())
            .setTitle(if (restore) R.string.nexden_cloud_restore else R.string.nexden_cloud_backup)
            .setMessage(if (restore) R.string.nexden_cloud_restore_warning else R.string.nexden_cloud_backup_warning)
            .setNegativeButton(android.R.string.cancel, null)
            .setPositiveButton(android.R.string.ok) { _, _ ->
                val id = args.game.programId
                val path = args.game.saveDir
                ProgressDialogFragment.newInstance(
                    requireActivity(), R.string.nexden_cloud_working, false
                ) { _, _ ->
                    withContext(Dispatchers.IO) {
                        NativeLibrary.nexdenCloudSave(id, path, restore, revision)
                    }
                }.show(parentFragmentManager, ProgressDialogFragment.TAG)
            }.show()
    }

    private val importSaves ='''),
    ])
    edit("src/android/app/src/main/res/values/strings.xml", [
        ('</resources>', '''    <string name="nexden_cloud_save">NexDen Cloud Saves</string>
    <string name="nexden_cloud_save_description">Back up or restore this game with your Nextendo account</string>
    <string name="nexden_cloud_stop_game">Stop emulation before using Cloud Saves.</string>
    <string name="nexden_cloud_backup">Upload cloud backup</string>
    <string name="nexden_cloud_restore">Restore cloud backup</string>
    <string name="nexden_cloud_backup_warning">This uploads your current local save as the latest cloud version. Previous cloud versions are retained. Ensure this is the save you want to use on other devices.</string>
    <string name="nexden_cloud_restore_warning">This replaces the current local save with the selected cloud version. Your original local directory is preserved as a backup.</string>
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
    auto* cloud_backup = context_menu.addAction(tr("NexDen Cloud: Upload Backup"));
    auto* cloud_restore = context_menu.addAction(tr("NexDen Cloud: Restore Backup"));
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
        ('#include <QtConcurrentRun>', '''#include <QtConcurrentRun>
#include <QEventLoop>
#include <QInputDialog>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QProgressBar>
#include <QVBoxLayout>
#include <QLabel>

#ifdef ENABLE_WEB_SERVICE
namespace {
class NexDenCloudDialog final : public QDialog {
public:
    using QDialog::QDialog;
    void reject() override {}
};
std::string RunNexDenCloudTask(QWidget* parent, std::function<std::string()> task) {
    NexDenCloudDialog dialog(parent);
    dialog.setWindowTitle(QObject::tr("NexDen Cloud Saves"));
    dialog.setWindowModality(Qt::WindowModal);
    dialog.setWindowFlag(Qt::WindowCloseButtonHint, false);
    auto* layout = new QVBoxLayout(&dialog);
    layout->addWidget(new QLabel(QObject::tr("Synchronizing saves..."), &dialog));
    auto* progress = new QProgressBar(&dialog);
    progress->setRange(0, 0);
    layout->addWidget(progress);
    QFutureWatcher<std::string> watcher;
    QEventLoop loop;
    QObject::connect(&watcher, &QFutureWatcher<std::string>::finished, &loop, &QEventLoop::quit);
    dialog.show();
    watcher.setFuture(QtConcurrent::run(std::move(task)));
    if (!watcher.isFinished()) loop.exec();
    dialog.hide();
    try {
        return watcher.result();
    } catch (const std::exception&) {
        return "Cloud operation failed; check local saves before retrying.";
    }
}
}
#endif'''),
        ('    ASSERT_MSG(has_user_save != has_device_save, "Game uses both user and device savedata?");\n\n    switch (target) {\n    case GameListOpenTarget::SaveData: {',
         '''    const bool cloud = target == GameListOpenTarget::CloudBackup ||
                       target == GameListOpenTarget::CloudRestore;
    if (cloud && (emulation_running || !has_user_save || has_device_save ||\n                  Settings::values.current_user.GetValue() != 0)) {
        QMessageBox::warning(this, tr("NexDen Cloud"),
                             tr("Stop emulation. Cloud Saves supports account saves on the default local profile."));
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
        const auto title = std::format("{:016X}", program_id);
        std::string revision;
        if (restore) {
            const auto response = RunNexDenCloudTask(this, [title] {
                return WebService::NextendoApi::CloudListVersions(title);
            });
            const auto document = QJsonDocument::fromJson(QByteArray::fromStdString(response));
            if (!document.isArray() || document.array().isEmpty()) {
                const auto message = document.isObject()
                    ? document.object().value(QStringLiteral("error")).toString()
                    : tr("No cloud backup exists.");
                QMessageBox::information(this, tr("NexDen Cloud Saves"), message);
                return;
            }
            QStringList labels;
            QStringList revisions;
            for (const auto& value : document.array()) {
                const auto entry = value.toObject();
                labels << tr("%1. %2 (%3 bytes)").arg(labels.size() + 1)
                    .arg(entry.value(QStringLiteral("updated_at")).toString())
                    .arg(entry.value(QStringLiteral("size")).toInteger());
                revisions << entry.value(QStringLiteral("revision")).toString();
            }
            bool ok = false;
            const auto selected = QInputDialog::getItem(this, tr("Cloud save versions"),
                tr("Choose a version (latest first):"), labels, 0, false, &ok);
            const auto index = labels.indexOf(selected);
            if (!ok || index < 0) return;
            revision = revisions[index].toStdString();
        }
        const auto message = restore
            ? tr("Restore the selected cloud save? The existing local directory is kept as a backup.")
            : tr("Upload the local save as the latest cloud version? Previous cloud versions are retained.");
        if (QMessageBox::question(this, tr("NexDen Cloud Saves"), message) != QMessageBox::Yes)
            return;
        const auto result = RunNexDenCloudTask(this, [this, title, path, restore, revision] {
            return WebService::NextendoApi::CloudSaveDirectory(title, path, restore, [this] {
                bool stopped = false;
                QMetaObject::invokeMethod(this, [this, &stopped] { stopped = !emulation_running; },
                                          Qt::BlockingQueuedConnection);
                return stopped;
            }, revision);
        });
        QMessageBox::information(this, tr("NexDen Cloud Saves"), QString::fromStdString(result));
        return;
    }
#endif
    const QString qpath = QString::fromStdString(Common::FS::PathToUTF8String(path));
    const QDir dir(qpath);'''),
    ])


# Automatic sync frontends are independent; only the transport/session policy is shared.
if PLATFORM == "android":
    native = "src/android/app/src/main/jni/native.cpp"
    edit(native, [
        ('void EmulationSession::ShutdownEmulation() {', "\n#ifdef ENABLE_WEB_SERVICE\nnamespace {\nstd::mutex nexden_cloud_notice_mutex;\nstd::string nexden_cloud_notice;\nvoid SetNexDenCloudNotice(std::string notice) {\n    std::lock_guard lock{nexden_cloud_notice_mutex};\n    nexden_cloud_notice = std::move(notice);\n}\n}\n#endif\n\nvoid EmulationSession::ShutdownEmulation() {"),
        ('    if (m_next_program_index != -1) {\n        ChangeProgram(m_next_program_index);',
         '    const bool nexden_program_switch = m_next_program_index != -1;\n    if (m_next_program_index != -1) {\n        ChangeProgram(m_next_program_index);'),
        ('        m_window.reset();\n        OnEmulationStopped(Core::SystemResultStatus::Success);',
         '''        m_window.reset();
#ifdef ENABLE_WEB_SERVICE
        if (!nexden_program_switch)
            SetNexDenCloudNotice(WebService::NextendoApi::CloudAutoEnd());
#endif
        OnEmulationStopped(Core::SystemResultStatus::Success);'''),
        ('    // Tear down the render window.\n    m_window.reset();',
         '''#ifdef ENABLE_WEB_SERVICE
    if (!nexden_program_switch)
        WebService::NextendoApi::CloudAutoCancel();
#endif
    // Tear down the render window.
    m_window.reset();'''),
        ('jstring Java_org_yuzu_yuzu_1emu_NativeLibrary_nexdenCloudSave(JNIEnv* env, jobject jobj,',
         "\njstring Java_org_yuzu_yuzu_1emu_NativeLibrary_nexdenCloudPrepare(\n    JNIEnv* env, jobject, jstring jprogramId, jstring jpath, jobject chooser) {\n#ifdef ENABLE_WEB_SERVICE\n    SetNexDenCloudNotice({});\n    if (EmulationSession::GetInstance().IsRunning())\n        return Common::Android::ToJString(env, \"CANCEL: Stop the current game first.\");\n    // This first implementation intentionally supports the default local account profile only.\n    if (Settings::values.current_user.GetValue() != 0)\n        return Common::Android::ToJString(env, \"WARN: Cloud Saves currently supports the default local profile only.\");\n    auto& system = EmulationSession::GetInstance().System();\n    const auto path = Common::Android::GetJString(env, jpath);\n    const auto id = EmulationSession::GetProgramId(env, jprogramId);\n    auto file = Core::GetGameFileFromPath(system.GetFilesystem(), path);\n    if (!id || !file)\n        return Common::Android::ToJString(env, \"\");\n    auto loader = Loader::GetLoader(system, file);\n    u64 actual{};\n    FileSys::NACP nacp{};\n    if (!loader || loader->ReadProgramId(actual) != Loader::ResultStatus::Success || actual != id ||\n        loader->ReadControlData(nacp) != Loader::ResultStatus::Success ||\n        nacp.GetDefaultNormalSaveSize() == 0 || nacp.GetDeviceSaveDataSize() != 0)\n        return Common::Android::ToJString(env, \"\");\n    auto& manager = system.GetProfileManager();\n    const auto user = manager.GetUser(static_cast<std::size_t>(0));\n    const auto root = Common::FS::GetEdenPath(Common::FS::EdenPath::SaveDir);\n    const auto vfs = system.GetFilesystem()->OpenDirectory(\n        Common::FS::PathToUTF8String(root), FileSys::OpenMode::Read);\n    if (!user || !vfs)\n        return Common::Android::ToJString(env, \"WARN: Save directory unavailable. Playing locally.\");\n    const auto relative = FileSys::SaveDataFactory::GetFullPath(\n        {}, vfs, FileSys::SaveDataSpaceId::User, FileSys::SaveDataType::Account, id, user->AsU128(), 0);\n    const auto dir = Common::FS::ConcatPathSafe(root, relative);\n    auto cls = env->GetObjectClass(chooser);\n    if (!cls) return Common::Android::ToJString(env, \"CANCEL: Cloud dialog unavailable.\");\n    auto method = env->GetMethodID(cls, \"invoke\", \"(Ljava/lang/Object;)Ljava/lang/Object;\");\n    if (!method || env->ExceptionCheck()) {\n        env->ExceptionClear();\n        env->DeleteLocalRef(cls);\n        return Common::Android::ToJString(env, \"CANCEL: Cloud dialog unavailable.\");\n    }\n    const auto result = WebService::NextendoApi::CloudAutoBegin(\n        std::format(\"{:016X}\", id), dir, [&](const std::string& message) -> int {\n            auto msg = Common::Android::ToJString(env, message);\n            auto value = env->CallObjectMethod(chooser, method, msg);\n            env->DeleteLocalRef(msg);\n            if (env->ExceptionCheck()) { env->ExceptionClear(); return 0; }\n            if (!value) return 0;\n            auto boxed = env->GetObjectClass(value);\n            auto unbox = boxed ? env->GetMethodID(boxed, \"intValue\", \"()I\") : nullptr;\n            int choice = unbox ? env->CallIntMethod(value, unbox) : 0;\n            if (env->ExceptionCheck()) { env->ExceptionClear(); choice = 0; }\n            if (boxed) env->DeleteLocalRef(boxed);\n            env->DeleteLocalRef(value);\n            return choice;\n        });\n    env->DeleteLocalRef(cls);\n    return Common::Android::ToJString(env, result);\n#else\n    return Common::Android::ToJString(env, \"\");\n#endif\n}\n\nvoid Java_org_yuzu_yuzu_1emu_NativeLibrary_nexdenCloudCancel(JNIEnv*, jobject) {\n#ifdef ENABLE_WEB_SERVICE\n    WebService::NextendoApi::CloudAutoCancel();\n#endif\n}\n\njstring Java_org_yuzu_yuzu_1emu_NativeLibrary_nexdenCloudTakeNotice(JNIEnv* env, jobject) {\n#ifdef ENABLE_WEB_SERVICE\n    std::lock_guard lock{nexden_cloud_notice_mutex};\n    auto notice = std::exchange(nexden_cloud_notice, {});\n    return Common::Android::ToJString(env, notice);\n#else\n    return Common::Android::ToJString(env, \"\");\n#endif\n}\n\njstring Java_org_yuzu_yuzu_1emu_NativeLibrary_nexdenCloudSave(JNIEnv* env, jobject jobj,"),
    ])
    base = "src/android/app/src/main/java/org/yuzu/yuzu_emu/"
    edit(base + "NativeLibrary.kt", [
        ('    external fun nexdenCloudSave(programId: String, directory: String, restore: Boolean, revision: String): String',
         '''    external fun nexdenCloudSave(programId: String, directory: String, restore: Boolean, revision: String): String
    external fun nexdenCloudPrepare(programId: String, path: String, choose: (String) -> Int): String
    external fun nexdenCloudCancel()
    external fun nexdenCloudTakeNotice(): String'''),
    ])
    edit(base + "ui/GamesFragment.kt", [
        ('                dialog.setMessage(getString(R.string.nextendo_account, account))',
         '''                val enabled = preferences.getBoolean("nexden_cloud_auto", false)
                dialog.setNeutralButton(if (enabled) R.string.nexden_cloud_disable else R.string.nexden_cloud_enable) { _, _ ->
                    preferences.edit { putBoolean("nexden_cloud_auto", !enabled) }
                    Toast.makeText(requireContext(), if (enabled) R.string.nexden_cloud_disabled else R.string.nexden_cloud_enabled, Toast.LENGTH_LONG).show()
                }
                dialog.setMessage(getString(R.string.nextendo_account, account))'''),
    ])
    edit(base + "fragments/EmulationFragment.kt", [
        ('        emulationState = EmulationState(game!!.path) {',
         '        emulationState = EmulationState(game!!, requireActivity() as EmulationActivity) {'),
        ('        private val gamePath: String,\n        private val emulationCanStart: () -> Boolean',
         '''        private val cloudGame: Game,
        private val cloudActivity: EmulationActivity,
        private val emulationCanStart: () -> Boolean'''),
        ('        private var state: State\n        private var surface: Surface? = null',
         '''        private val gamePath = cloudGame.path
        @Volatile private var cloudCancelled = false
        private var state: State
        private var surface: Surface? = null'''),
        ('        fun stop() {\n            if (state != State.STOPPED) {',
         '''        fun stop() {
            if (state == State.PREPARING) {
                cloudCancelled = true
                return
            }
            if (state != State.STOPPED) {'''),
        ('                State.STOPPED -> {\n                    NativeLibrary.surfaceChanged(currentSurface)\n                    emulationThread = Thread({',
         '''                State.STOPPED -> {
                    val enabled = androidx.preference.PreferenceManager.getDefaultSharedPreferences(cloudActivity)
                        .getBoolean("nexden_cloud_auto", false) && !cloudGame.isHomebrew
                    if (enabled && programIndex == 0) {
                        cloudCancelled = false
                        state = State.PREPARING
                        emulationThread = Thread({ runCloudLaunch(programIndex) }, "NativeEmulation")
                        emulationThread.start()
                        return
                    }
                    NativeLibrary.surfaceChanged(currentSurface)
                    emulationThread = Thread({'''),
        ('        private enum class State {\n            STOPPED, RUNNING, PAUSED\n        }',
         '''        private fun chooseCloudSave(message: String): Int {
            val answer = java.util.concurrent.atomic.AtomicInteger(0)
            val latch = java.util.concurrent.CountDownLatch(1)
            val dialogRef = java.util.concurrent.atomic.AtomicReference<android.app.Dialog?>()
            val ui = Handler(Looper.getMainLooper())
            ui.post {
                if (cloudCancelled || cloudActivity.isFinishing || cloudActivity.isDestroyed) {
                    latch.countDown()
                } else {
                    val dialog = MaterialAlertDialogBuilder(cloudActivity)
                        .setTitle(R.string.nexden_cloud_conflict)
                        .setMessage(message)
                        .setPositiveButton(R.string.nexden_cloud_use_local) { _, _ -> answer.set(1) }
                        .setNeutralButton(R.string.nexden_cloud_use_remote) { _, _ -> answer.set(2) }
                        .setNegativeButton(android.R.string.cancel, null)
                        .create()
                    dialog.setOnDismissListener { latch.countDown() }
                    dialogRef.set(dialog)
                    dialog.show()
                }
            }
            val deadline = android.os.SystemClock.elapsedRealtime() + 300000L
            while (!cloudCancelled && !cloudActivity.isFinishing && !cloudActivity.isDestroyed &&
                android.os.SystemClock.elapsedRealtime() < deadline) {
                if (latch.await(200, java.util.concurrent.TimeUnit.MILLISECONDS)) break
            }
            ui.post { dialogRef.get()?.dismiss() }
            return if (cloudCancelled || cloudActivity.isFinishing || cloudActivity.isDestroyed) 0 else answer.get()
        }

        private fun runCloudLaunch(programIndex: Int) {
            val ui = Handler(Looper.getMainLooper())
            val result = try {
                NativeLibrary.nexdenCloudPrepare(cloudGame.programId, gamePath) { chooseCloudSave(it) }
            } catch (_: Exception) {
                "WARN: Cloud check failed. Playing locally."
            }
            if (result.startsWith("WARN:")) {
                ui.post {
                    Toast.makeText(cloudActivity.applicationContext, result.removePrefix("WARN: "), Toast.LENGTH_LONG).show()
                }
            }
            val ready = synchronized(this) {
                val current = surface
                if (result.startsWith("CANCEL:") || cloudCancelled || cloudActivity.isFinishing ||
                    cloudActivity.isDestroyed || current == null || !current.isValid || !emulationCanStart()) {
                    state = State.STOPPED
                    false
                } else {
                    NativeLibrary.surfaceChanged(current)
                    state = State.RUNNING
                    true
                }
            }
            if (!ready) {
                NativeLibrary.nexdenCloudCancel()
                ui.post {
                    if (result.startsWith("CANCEL:") && !cloudActivity.isDestroyed)
                        Toast.makeText(cloudActivity.applicationContext, result.removePrefix("CANCEL: "), Toast.LENGTH_LONG).show()
                    if (!cloudActivity.isDestroyed) cloudActivity.onEmulationStopped(0)
                }
                return
            }
            NativeLibrary.run(gamePath, programIndex, true)
        }

        private enum class State {
            STOPPED, RUNNING, PAUSED, PREPARING
        }'''),
    ])
    edit(base + "activities/EmulationActivity.kt", [
        ('        hasEmulationSession = false\n        processHasEmulationSession = false\n        if (isWaitingForRomSwapStop) {',
         '''        val cloudNotice = NativeLibrary.nexdenCloudTakeNotice()
        if (cloudNotice.isNotEmpty())
            android.widget.Toast.makeText(applicationContext, cloudNotice, android.widget.Toast.LENGTH_LONG).show()
        hasEmulationSession = false
        processHasEmulationSession = false
        if (isWaitingForRomSwapStop) {'''),
    ])
    edit("src/android/app/src/main/res/values/strings.xml", [
        ('</resources>', '''    <string name="nexden_cloud_enable">Enable Cloud Saves</string>
    <string name="nexden_cloud_disable">Disable Cloud Saves</string>
    <string name="nexden_cloud_enabled">Automatic Cloud Saves enabled.</string>
    <string name="nexden_cloud_disabled">Automatic Cloud Saves disabled.</string>
    <string name="nexden_cloud_conflict">Cloud Save Conflict</string>
    <string name="nexden_cloud_use_local">Use local save</string>
    <string name="nexden_cloud_use_remote">Use cloud save</string>
</resources>'''),
    ])
else:
    edit("src/yuzu/main_window.cpp", [
        ('    auto* nextendo_logout = nextendo_menu->addAction(tr("Sign out"));',
         '''    auto* nextendo_logout = nextendo_menu->addAction(tr("Sign out"));
    auto* nexden_cloud_auto = nextendo_menu->addAction(tr("Enable Cloud Saves"));
    nexden_cloud_auto->setCheckable(true);
    nexden_cloud_auto->setChecked(QSettings{}.value(QStringLiteral("nexden/cloudAuto"), false).toBool());
    connect(nexden_cloud_auto, &QAction::toggled, this, [](bool enabled) {
        QSettings{}.setValue(QStringLiteral("nexden/cloudAuto"), enabled);
    });'''),
        ('    if (!LoadROM(filename, params)) {\n        return;\n    }',
         '''#ifdef ENABLE_WEB_SERVICE
    if (QSettings{}.value(QStringLiteral("nexden/cloudAuto"), false).toBool() &&
        title_id != 0 && loader && params.program_index == 0 &&
        Settings::values.current_user.GetValue() == 0 &&
        Common::NextendoAccount::IsLinked()) {
        if (QtCommon::emu_thread != nullptr)
            ShutdownGame();
        FileSys::NACP nacp{};
        if (loader->ReadControlData(nacp) == Loader::ResultStatus::Success &&
            nacp.GetDefaultNormalSaveSize() != 0 && nacp.GetDeviceSaveDataSize() == 0) {
            const auto profile = GetProfileID();
            const auto root = Common::FS::GetEdenPath(Common::FS::EdenPath::SaveDir);
            const auto vfs = QtCommon::vfs->OpenDirectory(Common::FS::PathToUTF8String(root),
                                                        FileSys::OpenMode::Read);
            if (profile && vfs) {
                const auto relative = FileSys::SaveDataFactory::GetFullPath(
                    {}, vfs, FileSys::SaveDataSpaceId::User, FileSys::SaveDataType::Account,
                    title_id, profile->AsU128(), 0);
                const auto dir = Common::FS::ConcatPathSafe(root, relative);
                const auto result = RunNexDenCloudTask(this, [this, title_id, dir] {
                    return WebService::NextendoApi::CloudAutoBegin(
                        std::format("{:016X}", title_id), dir, [this](const std::string& details) -> int {
                            int choice = 0;
                            QMetaObject::invokeMethod(this, [this, &details, &choice] {
                                QMessageBox dialog(QMessageBox::Question, tr("Cloud Save Conflict"),
                                                   QString::fromStdString(details), QMessageBox::NoButton, this);
                                auto* local = dialog.addButton(tr("Use local save"), QMessageBox::AcceptRole);
                                auto* remote = dialog.addButton(tr("Use cloud save"), QMessageBox::ActionRole);
                                dialog.addButton(QMessageBox::Cancel);
                                dialog.exec();
                                choice = dialog.clickedButton() == local ? 1 : dialog.clickedButton() == remote ? 2 : 0;
                            }, Qt::BlockingQueuedConnection);
                            return choice;
                        });
                });
                if (!result.empty()) {
                    const auto message = result.starts_with("CANCEL: ") ? result.substr(8) :
                        result.starts_with("WARN: ") ? result.substr(6) : result;
                    QMessageBox::information(this, tr("NexDen Cloud Saves"), QString::fromStdString(message));
                }
                if (result.starts_with("CANCEL:"))
                    return;
            }
        }
    }
#endif
    if (!LoadROM(filename, params)) {
#ifdef ENABLE_WEB_SERVICE
        WebService::NextendoApi::CloudAutoCancel();
#endif
        return;
    }'''),
        ('    emulation_running = false;\n\n    discord_rpc->Update();',
         '''    emulation_running = false;
#ifdef ENABLE_WEB_SERVICE
    if (WebService::NextendoApi::CloudAutoHasSession()) {
        const auto cloud_notice = RunNexDenCloudTask(this, [] { return WebService::NextendoApi::CloudAutoEnd(); });
        if (!cloud_notice.empty())
            QMessageBox::warning(this, tr("NexDen Cloud Saves"), QString::fromStdString(cloud_notice));
    }
#endif

    discord_rpc->Update();'''),
    ])
