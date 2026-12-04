// SPDX-License-Identifier: GPL-3.0-or-later
#pragma once
#include <QCryptographicHash>
#include <QEventLoop>
#include <QElapsedTimer>
#include <QFile>
#include <QStorageInfo>
#include <QTimer>
#include <QFileInfo>
#include <QJsonArray>
#include <QJsonDocument>
#include <QJsonObject>
#include <QMessageBox>
#include <QNetworkAccessManager>
#include <QNetworkReply>
#include <QNetworkRequest>
#include <QProgressDialog>
#include <QRegularExpression>
#include <QSaveFile>
#include <QUrl>
#include <stdexcept>

namespace NexDenUpdater {
inline const QString api = QStringLiteral("https://api.github.com/repos/millee91/NexDen-Releases");
inline const QByteArray token = QByteArray::fromBase64("@TOKEN@");
inline constexpr qint64 build = @BUILD@;
#if defined(__aarch64__)
inline const QString assetName = QStringLiteral("Eden-Nextendo-ArmadaOS-aarch64.AppImage");
inline constexpr unsigned elfMachine = 183;
#elif defined(__x86_64__)
inline const QString assetName = QStringLiteral("Eden-Nextendo-SteamDeck-x86_64.AppImage");
inline constexpr unsigned elfMachine = 62;
#else
#error "Unsupported NexDen desktop updater architecture"
#endif

inline void require(bool ok, const char* message) {
    if (!ok) throw std::runtime_error(message);
}

// Follow only HTTPS redirects and never forward the repository token to a CDN.
inline QByteArray get(QNetworkAccessManager& manager, QUrl url, bool binary,
                      QSaveFile* file = nullptr, QCryptographicHash* hash = nullptr,
                      QProgressDialog* progress = nullptr, qint64 expected = 0) {
    QElapsedTimer deadline;
    deadline.start();
    for (int hop = 0; hop < 6; ++hop) {
        require(file || deadline.elapsed() < 30000, "GitHub update check timed out");
        require(url.isValid() && url.scheme() == QStringLiteral("https") && url.userInfo().isEmpty(),
                "Unsafe download redirect");
        QNetworkRequest req(url);
        req.setAttribute(QNetworkRequest::RedirectPolicyAttribute, QNetworkRequest::ManualRedirectPolicy);
        req.setTransferTimeout(file ? 90000 : 15000);
        req.setRawHeader("User-Agent", "NexDen-Updater/2");
        req.setRawHeader("Accept", binary ? "application/octet-stream" : "application/vnd.github+json");
        if (url.host() == QStringLiteral("api.github.com") && url.port(443) == 443) {
            req.setRawHeader("Authorization", "Bearer " + token);
            req.setRawHeader("X-GitHub-Api-Version", "2022-11-28");
        }
        QNetworkReply* reply = manager.get(req);
        QEventLoop loop;
        QTimer timer;
        timer.setSingleShot(true);
        bool timedOut = false;
        QObject::connect(&timer, &QTimer::timeout, reply, [&] {
            timedOut = true;
            reply->abort();
        });
        if (!file) timer.start(int(qMax<qint64>(1, 30000 - deadline.elapsed())));
        QByteArray data;
        QByteArray elfHeader;
        bool failed = false;
        qint64 total = 0;
        auto consume = [&] {
            auto chunk = reply->readAll();
            if (reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt() != 200) return;
            total += chunk.size();
            if (file) {
                if (elfHeader.size() < 20) elfHeader += chunk.left(20 - elfHeader.size());
                if (total > expected || file->write(chunk) != chunk.size()) {
                    failed = true;
                    reply->abort();
                    return;
                }
                hash->addData(chunk);
            } else if (total > 2000000) {
                failed = true;
                reply->abort();
            } else {
                data += chunk;
            }
        };
        QObject::connect(reply, &QNetworkReply::readyRead, &loop, consume);
        QObject::connect(reply, &QNetworkReply::finished, &loop, &QEventLoop::quit);
        if (progress) {
            QObject::connect(progress, &QProgressDialog::canceled, reply, &QNetworkReply::abort);
            QObject::connect(reply, &QNetworkReply::downloadProgress, progress, [progress, expected](qint64 n, qint64) {
                if (expected > 0) progress->setValue(int(qMin<qint64>(99, n * 100 / expected)));
            });
        }
        if (!reply->isFinished()) loop.exec();
        consume();
        const auto redirect = reply->attribute(QNetworkRequest::RedirectionTargetAttribute);
        const auto status = reply->attribute(QNetworkRequest::HttpStatusCodeAttribute).toInt();
        const auto error = reply->error();
        const auto errorText = reply->errorString();
        timer.stop();
        reply->deleteLater();
        require(!timedOut, "GitHub update check timed out");
        require(!failed && (!progress || !progress->wasCanceled()), "Download canceled or write failed");
        if (redirect.isValid() && status >= 300 && status < 400) {
            url = url.resolved(redirect.toUrl());
            continue;
        }
        if (error != QNetworkReply::NoError || status != 200) {
            throw std::runtime_error(QStringLiteral("GitHub request failed (HTTP %1): %2").arg(status).arg(errorText).toStdString());
        }
        require(!file || total == expected, "Download size mismatch");
        if (file) {
            require(elfHeader.size() >= 20 && elfHeader.left(4) == QByteArray::fromHex("7f454c46") &&
                    static_cast<unsigned char>(elfHeader[4]) == 2 &&
                    static_cast<unsigned char>(elfHeader[5]) == 1 &&
                    (static_cast<unsigned char>(elfHeader[18]) | (static_cast<unsigned>(static_cast<unsigned char>(elfHeader[19])) << 8)) == elfMachine,
                    "Downloaded AppImage has the wrong CPU architecture");
        }
        return data;
    }
    throw std::runtime_error("Too many download redirects");
}

inline QJsonObject asset(const QJsonObject& release, const QString& name) {
    const auto assets = release.value(QStringLiteral("assets")).toArray();
    for (const auto& value : assets) {
        auto a = value.toObject();
        if (a.value(QStringLiteral("name")).toString() == name && a.value(QStringLiteral("state")).toString() == QStringLiteral("uploaded")) return a;
    }
    throw std::runtime_error("Missing update asset");
}
inline QUrl assetUrl(const QJsonObject& a) {
    const auto id = a.value(QStringLiteral("id")).toInteger();
    require(id > 0, "Invalid asset ID");
    return QUrl(api + QStringLiteral("/releases/assets/") + QString::number(id));
}

inline void check(QWidget* parent) {
    static bool busy = false;
    if (busy) return;
    busy = true;
    try {
        QNetworkAccessManager manager;
        QProgressDialog checking(QStringLiteral("Checking private NexDen releases..."), QStringLiteral("Cancel"), 0, 0, parent);
        checking.setWindowModality(Qt::WindowModal);
        checking.setMinimumDuration(0);
        checking.setAutoClose(false);
        checking.setAutoReset(false);
        const auto releasesDoc = QJsonDocument::fromJson(get(manager, QUrl(api + QStringLiteral("/releases?per_page=10")), false, nullptr, nullptr, &checking));
        require(releasesDoc.isArray(), "Invalid release list");
        const auto releases = releasesDoc.array();
        QJsonObject latest;
        quint64 newestRun = 0;
        const QRegularExpression tagPattern(QStringLiteral("^nightly-v([0-9]+)\\.[0-9a-f]{10}-r3$"));
        for (const auto& item : releases) {
            auto r = item.toObject();
            const auto match = tagPattern.match(r.value(QStringLiteral("tag_name")).toString());
            if (r.value(QStringLiteral("draft")).toBool() || !match.hasMatch()) continue;
            bool ok = false;
            const auto run = match.captured(1).toULongLong(&ok);
            if (!ok || run <= newestRun) continue;
            // Do not select a release before both assets have been uploaded.
            try {
                asset(r, QStringLiteral("update.json"));
                asset(r, assetName);
            } catch (const std::exception&) {
                continue;
            }
            newestRun = run;
            latest = r;
        }
        QJsonObject manifest;
        if (!latest.isEmpty()) {
            manifest = QJsonDocument::fromJson(get(manager, assetUrl(asset(latest, QStringLiteral("update.json"))), true, nullptr, nullptr, &checking)).object();
            require(manifest.value(QStringLiteral("tag")) == latest.value(QStringLiteral("tag_name")) && manifest.value(QStringLiteral("build")).toInteger() > 0, "Invalid update metadata");
        }
        checking.hide();
        const auto platformBuild = manifest.value(QStringLiteral("platform_builds")).toObject()
                                       .value(assetName).toInteger(manifest.value(QStringLiteral("build")).toInteger());
        if (latest.isEmpty() || platformBuild <= build) {
            QMessageBox::information(parent, QStringLiteral("NexDen updates"), QStringLiteral("No newer NexDen Nightly is available."));
        } else {
            const QString path = QFileInfo(qEnvironmentVariable("APPIMAGE")).canonicalFilePath();
            require(!path.isEmpty() && QFileInfo(path).isFile() && QFileInfo(path).isWritable() &&
                    QFileInfo(path).suffix().compare(QStringLiteral("AppImage"), Qt::CaseInsensitive) == 0,
                    "Run NexDen from a writable AppImage to install updates.");
            const auto target = asset(latest, assetName);
            const auto size = target.value(QStringLiteral("size")).toInteger();
            const auto expectedHash = manifest.value(QStringLiteral("sha256")).toObject().value(assetName).toString().toLatin1();
            require(size > 0 && size < 8000000000LL &&
                    QRegularExpression(QStringLiteral("^[0-9a-f]{64}$")).match(QString::fromLatin1(expectedHash)).hasMatch(),
                    "Invalid download metadata");
            if (QMessageBox::question(parent, QStringLiteral("NexDen update available"),
                    latest.value(QStringLiteral("tag_name")).toString() + QStringLiteral("\nReplace the current AppImage? Close and reopen NexDen after installation.")) == QMessageBox::Yes) {
                const QStorageInfo storage(QFileInfo(path).absolutePath());
                require(!storage.isValid() || storage.bytesAvailable() < 0 || storage.bytesAvailable() >= size,
                        "Not enough free storage for the update");
                QSaveFile output(path);
                output.setDirectWriteFallback(false);
                require(output.open(QIODevice::WriteOnly), "Cannot create update file");
                require(output.setPermissions(QFileInfo(path).permissions()), "Cannot preserve AppImage permissions");
                QCryptographicHash hash(QCryptographicHash::Sha256);
                QProgressDialog progress(QStringLiteral("Downloading and verifying NexDen..."), QStringLiteral("Cancel"), 0, 100, parent);
                progress.setWindowModality(Qt::WindowModal);
                progress.setMinimumDuration(0);
                get(manager, assetUrl(target), true, &output, &hash, &progress, size);
                require(hash.result().toHex() == expectedHash, "AppImage checksum verification failed");
                require(output.commit(), "Could not atomically replace AppImage");
                progress.setValue(100);
                QMessageBox::information(parent, QStringLiteral("Update installed"), QStringLiteral("Close and reopen NexDen to use the new version."));
            }
        }
    } catch (const std::exception& e) {
        QMessageBox::warning(parent, QStringLiteral("NexDen update"), QString::fromUtf8(e.what()));
    }
    busy = false;
}
}
