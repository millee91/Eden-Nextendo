// SPDX-License-Identifier: GPL-3.0-or-later
package org.yuzu.yuzu_emu.utils

import android.app.Activity
import android.content.Intent
import android.content.pm.PackageManager
import android.net.Uri
import android.provider.Settings
import android.util.Base64
import androidx.appcompat.app.AlertDialog
import androidx.core.content.FileProvider
import okhttp3.OkHttpClient
import okhttp3.Request
import org.json.JSONArray
import org.json.JSONObject
import java.io.File
import java.io.ByteArrayOutputStream
import java.util.concurrent.atomic.AtomicBoolean
import java.security.MessageDigest
import java.util.concurrent.TimeUnit

object NexDenUpdater {
    private const val api = "https://api.github.com/repos/millee91/NexDen-Releases"
    private const val assetName = "Eden-Nextendo-Android-arm64.apk"
    private const val build = @BUILD@L
    private val token = String(Base64.decode("@TOKEN@", Base64.DEFAULT), Charsets.UTF_8)
    private val http = OkHttpClient.Builder()
        .followSslRedirects(false)
        .connectTimeout(15, TimeUnit.SECONDS)
        .readTimeout(90, TimeUnit.SECONDS)
        .build()
    private val metadataHttp = http.newBuilder()
        .readTimeout(15, TimeUnit.SECONDS)
        .callTimeout(30, TimeUnit.SECONDS)
        .build()
    private val busy = AtomicBoolean(false)

    private fun request(url: String, binary: Boolean = false, download: Boolean = false) =
        (if (download) http else metadataHttp).newCall(Request.Builder().url(url)
            .header("Authorization", "Bearer " + token)
            .header("Accept", if (binary) "application/octet-stream" else "application/vnd.github+json")
            .header("X-GitHub-Api-Version", "2022-11-28")
            .build()).execute()

    private fun text(url: String, binary: Boolean = false): String =
        request(url, binary).use { response ->
            check(response.isSuccessful) { "GitHub HTTP " + response.code }
            val body = response.body ?: error("Empty response")
            check(body.contentLength() <= 2_000_000L) { "Unexpected metadata size" }
            body.byteStream().use { input ->
                val output = ByteArrayOutputStream()
                val buffer = ByteArray(8192)
                while (true) {
                    val count = input.read(buffer)
                    if (count < 0) break
                    check(output.size() + count <= 2_000_000) { "Unexpected metadata size" }
                    output.write(buffer, 0, count)
                }
                output.toString(Charsets.UTF_8.name())
            }
        }

    private data class Update(val tag: String, val id: Long, val size: Long, val hash: String)

    private fun asset(release: JSONObject, name: String): JSONObject {
        val assets = release.getJSONArray("assets")
        for (i in 0 until assets.length()) {
            val a = assets.getJSONObject(i)
            if (a.getString("name") == name && a.getString("state") == "uploaded") return a
        }
        error("Missing release asset: " + name)
    }

    private fun latest(): Update? {
        val releases = JSONArray(text(api + "/releases?per_page=10"))
        var newest: JSONObject? = null
        var newestRun = 0L
        val tagPattern = Regex("nightly-v([0-9]+)\\\\.[0-9a-f]{10}-r3")
        for (i in 0 until releases.length()) {
            val r = releases.getJSONObject(i)
            val run = tagPattern.matchEntire(r.getString("tag_name"))
                ?.groupValues?.get(1)?.toLongOrNull() ?: continue
            if (r.getBoolean("draft") || run <= newestRun) continue
            if (runCatching { asset(r, "update.json"); asset(r, assetName) }.isFailure) continue
            newestRun = run
            newest = r
        }
        val release = newest ?: return null
        val manifestId = asset(release, "update.json").getLong("id")
        val manifest = JSONObject(text(api + "/releases/assets/" + manifestId, true))
        check(manifest.getString("tag") == release.getString("tag_name")) { "Release metadata mismatch" }
        val platformBuild = manifest.optJSONObject("platform_builds")?.optLong(assetName, manifest.getLong("build")) ?: manifest.getLong("build")
        if (platformBuild <= build) return null
        val apk = asset(release, assetName)
        val hash = manifest.getJSONObject("sha256").getString(assetName)
        check(hash.matches(Regex("[0-9a-f]{64}"))) { "Invalid checksum" }
        val size = apk.getLong("size")
        check(size in 1..8_000_000_000L) { "Invalid download size" }
        return Update(release.getString("tag_name"), apk.getLong("id"), size, hash)
    }

    private fun download(activity: Activity, update: Update): File {
        check(activity.cacheDir.usableSpace >= update.size) { "Not enough free storage for the update" }
        val file = File.createTempFile("nexden-update-", ".apk", activity.cacheDir)
        try {
            val digest = MessageDigest.getInstance("SHA-256")
            var count = 0L
            request(api + "/releases/assets/" + update.id, true, download = true).use { response ->
                check(response.isSuccessful) { "Download HTTP " + response.code }
                val body = response.body ?: error("Empty APK")
                body.byteStream().use { input ->
                    file.outputStream().use { output ->
                        val buffer = ByteArray(128 * 1024)
                        while (true) {
                            val n = input.read(buffer)
                            if (n < 0) break
                            count += n
                            check(count <= update.size) { "Unexpected APK size" }
                            digest.update(buffer, 0, n)
                            output.write(buffer, 0, n)
                        }
                    }
                }
            }
            check(count == update.size && digest.digest().joinToString("") { "%02x".format(it.toInt() and 255) } == update.hash) {
                "APK checksum verification failed"
            }
            val pm = activity.packageManager
            val archive = pm.getPackageArchiveInfo(file.absolutePath, PackageManager.GET_SIGNING_CERTIFICATES)
                ?: error("Invalid APK")
            val installed = pm.getPackageInfo(activity.packageName, PackageManager.GET_SIGNING_CERTIFICATES)
            check(archive.packageName == activity.packageName && archive.longVersionCode > installed.longVersionCode) {
                "Wrong package or non-newer APK"
            }
            val current = installed.signingInfo?.apkContentsSigners?.toSet()
            check(current != null && current == archive.signingInfo?.apkContentsSigners?.toSet()) {
                "APK signing certificate mismatch"
            }
            return file
        } catch (e: Exception) {
            file.delete()
            throw e
        }
    }

    private fun message(activity: Activity, text: String) {
        if (!activity.isFinishing && !activity.isDestroyed) {
            AlertDialog.Builder(activity).setTitle("NexDen updates").setMessage(text)
                .setPositiveButton("OK", null).show()
        }
    }

    private fun <T> work(activity: Activity, title: String, task: () -> T, done: (T) -> Unit) {
        if (!busy.compareAndSet(false, true)) return
        val dialog = AlertDialog.Builder(activity).setTitle(title)
            .setMessage("Please keep NexDen open.").setCancelable(false).show()
        Thread {
            val result = runCatching(task)
            activity.runOnUiThread {
                busy.set(false)
                if (!activity.isFinishing && !activity.isDestroyed) {
                    dialog.dismiss()
                    runCatching { result.fold(done) { message(activity, it.message?.take(200) ?: "Update failed") } }
                        .onFailure { message(activity, it.message?.take(200) ?: "Update failed") }
                }
            }
        }.start()
    }

    fun check(activity: Activity) {
        work(activity, "Checking for updates", ::latest) { update ->
            if (update == null) {
                message(activity, "No newer NexDen Nightly is available.")
            } else {
                AlertDialog.Builder(activity).setTitle("NexDen update available")
                    .setMessage(update.tag + "\nDownload and install the new APK?")
                    .setNegativeButton("Cancel", null)
                    .setPositiveButton("Download") { _, _ ->
                        if (!activity.packageManager.canRequestPackageInstalls()) {
                            AlertDialog.Builder(activity).setTitle("Allow APK installation")
                                .setMessage("Allow installation from NexDen, then check for updates again.")
                                .setPositiveButton("Settings") { _, _ ->
                                    activity.startActivity(Intent(Settings.ACTION_MANAGE_UNKNOWN_APP_SOURCES,
                                        Uri.parse("package:" + activity.packageName)))
                                }.setNegativeButton("Cancel", null).show()
                        } else {
                            work(activity, "Downloading update", { download(activity, update) }) { file ->
                                val uri = FileProvider.getUriForFile(activity, activity.packageName + ".provider", file)
                                activity.startActivity(Intent(Intent.ACTION_VIEW).setDataAndType(uri,
                                    "application/vnd.android.package-archive")
                                    .addFlags(Intent.FLAG_GRANT_READ_URI_PERMISSION))
                            }
                        }
                    }.show()
            }
        }
    }
}
