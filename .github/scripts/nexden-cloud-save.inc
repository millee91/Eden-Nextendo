// NexDen Cloud pilot. The only cloud endpoint is the privately hosted service.
namespace {
constexpr std::size_t CloudLimit = 64ULL * 1024 * 1024;
constexpr std::string_view CloudMagic = "NEXDEN-SAVE-1\n";
namespace fs = std::filesystem;
struct CloudReply {
    int status = 0;
    std::string body;
    std::string etag;
    std::string hash;
};

bool CloudTitle(std::string_view title) {
    return title.size() == 16 && std::all_of(title.begin(), title.end(), [](char c) {
        return (c >= '0' && c <= '9') || (c >= 'A' && c <= 'F');
    });
}

bool CloudPath(std::string_view name) {
    if (name.empty() || name.size() > 4096 || name.front() == '/' || name.back() == '/')
        return false;
    for (unsigned char c : name) {
        if (c < 32 || c == 127 || c == '\\' || c == ':')
            return false;
    }
    std::size_t start = 0;
    unsigned depth = 0;
    while (start < name.size()) {
        auto end = name.find('/', start);
        if (end == std::string_view::npos)
            end = name.size();
        auto part = name.substr(start, end - start);
        if (part.empty() || part == "." || part == ".." || part.size() > 255 || ++depth > 64)
            return false;
        start = end + 1;
    }
    return true;
}

void CloudU32(std::string& out, std::uint32_t n) {
    for (unsigned i = 0; i < 4; ++i)
        out.push_back(static_cast<char>((n >> (8 * i)) & 255));
}

std::uint32_t CloudReadU32(std::string_view& in) {
    if (in.size() < 4)
        throw std::runtime_error("Truncated cloud archive");
    std::uint32_t n = 0;
    for (unsigned i = 0; i < 4; ++i)
        n |= static_cast<std::uint32_t>(static_cast<unsigned char>(in[i])) << (8 * i);
    in.remove_prefix(4);
    return n;
}

std::string CloudPack(const fs::path& dir, const std::string& title) {
    if (!fs::is_directory(fs::symlink_status(dir)))
        throw std::runtime_error("No local save directory");
    std::vector<std::pair<std::string, fs::path>> entries;
    for (const auto& e : fs::recursive_directory_iterator(dir)) {
        auto st = e.symlink_status();
        if (!fs::is_regular_file(st) && !fs::is_directory(st))
            throw std::runtime_error("Unsupported save entry (symlink or special file)");
        auto name = e.path().lexically_relative(dir).generic_string();
        if (!CloudPath(name) || entries.size() >= 10000)
            throw std::runtime_error("Unsupported save path or too many entries");
        entries.emplace_back(std::move(name), e.path());
    }
    if (entries.empty())
        throw std::runtime_error("No local save files");
    std::sort(entries.begin(), entries.end(), [](const auto& a, const auto& b) {
        return a.first < b.first;
    });
    std::string out{CloudMagic};
    out += title;
    bool has_file = false;
    for (const auto& [name, path] : entries) {
        auto st = fs::symlink_status(path);
        bool is_dir = fs::is_directory(st);
        if (!is_dir && !fs::is_regular_file(st))
            throw std::runtime_error("Save changed while reading");
        auto n = is_dir ? std::uintmax_t{0} : fs::file_size(path);
        if (n > CloudLimit || out.size() + 9 + name.size() + n > CloudLimit)
            throw std::runtime_error("Save exceeds 64 MiB archive limit");
        out.push_back(is_dir ? 'D' : 'F');
        CloudU32(out, static_cast<std::uint32_t>(name.size()));
        CloudU32(out, static_cast<std::uint32_t>(n));
        out += name;
        if (!is_dir) {
            has_file = true;
            std::ifstream file(path, std::ios::binary);
            if (!file)
                throw std::runtime_error("Cannot read local save");
            auto offset = out.size();
            out.resize(offset + static_cast<std::size_t>(n));
            if (n && !file.read(out.data() + offset, static_cast<std::streamsize>(n)))
                throw std::runtime_error("Save changed while reading");
            if (file.peek() != std::char_traits<char>::eof())
                throw std::runtime_error("Save changed while reading");
        }
    }
    if (!has_file)
        throw std::runtime_error("No local save files");
    return out;
}

void CloudUnpack(std::string_view in, const fs::path& stage, const std::string& title) {
    if (in.size() > CloudLimit || !in.starts_with(CloudMagic))
        throw std::runtime_error("Invalid NexDen archive");
    in.remove_prefix(CloudMagic.size());
    if (!in.starts_with(title))
        throw std::runtime_error("Cloud archive belongs to another title");
    in.remove_prefix(title.size());
    std::set<std::string> seen;
    bool has_file = false;
    while (!in.empty()) {
        char type = in.front();
        in.remove_prefix(1);
        auto len = CloudReadU32(in);
        auto size = CloudReadU32(in);
        if (len > 4096 || len > in.size())
            throw std::runtime_error("Invalid archive path length");
        std::string name{in.substr(0, len)};
        in.remove_prefix(len);
        if (!CloudPath(name) || !seen.insert(name).second || seen.size() > 10000 ||
            size > in.size() || (type != 'D' && type != 'F') || (type == 'D' && size != 0))
            throw std::runtime_error("Invalid archive entry");
        const auto dest = stage / fs::path{name};
        if (type == 'D') {
            if (!fs::create_directory(dest))
                throw std::runtime_error("Duplicate archive directory");
        } else {
            if (!fs::is_directory(dest.parent_path()) || fs::exists(dest))
                throw std::runtime_error("Invalid archive directory structure");
            std::ofstream file(dest, std::ios::binary | std::ios::trunc);
            if (!file || (size && !file.write(in.data(), static_cast<std::streamsize>(size))))
                throw std::runtime_error("Cannot write staged save");
            file.close();
            if (!file)
                throw std::runtime_error("Cannot close staged save");
            has_file = true;
        }
        in.remove_prefix(size);
    }
    if (!has_file)
        throw std::runtime_error("Empty cloud archive");
}

CloudReply CloudRequest(const std::string& title, const std::string* data,
                        const std::string& revision, u64 generation, bool renew) {
    auto request = [&]() -> CloudReply {
        if (Common::NextendoAccount::GetGeneration() != generation)
            return {};
        const auto token = Common::NextendoAccount::GetToken();
        if (token.empty() || Common::NextendoAccount::GetGeneration() != generation)
            return {};
        httplib::Client client{NexDenCloudUrl};
        client.set_connection_timeout(10);
        client.set_read_timeout(90);
        client.set_write_timeout(90);
        client.set_follow_location(false);
        if (!ApplyCaCertPath(client))
            return {};
        httplib::Headers headers{{"Authorization", "Bearer " + token},
                                 {"User-Agent", "NexDen Cloud"}};
        if (data) {
            if (revision.empty())
                headers.emplace("If-None-Match", "*");
            else
                headers.emplace("If-Match", revision);
            headers.emplace("X-Save-SHA256", Common::HexToString(Sha256(*data), false));
        }
        const auto path = "/v1/saves/" + title;
        auto result = data ? client.Put(path, headers, *data, "application/octet-stream")
                           : client.Get(path, headers);
        if (!result || Common::NextendoAccount::GetGeneration() != generation)
            return {};
        return {result->status, std::move(result->body), result->get_header_value("ETag"),
                result->get_header_value("X-Save-SHA256")};
    };
    auto result = request();
    // An ordinary Nextendo login remains direct. Only an explicit cloud action requests
    // a refresh through our server if the current token lacks its verified grant proof.
    if (renew && result.status == 401 &&
        Common::NextendoAccount::GetGeneration() == generation &&
        RefreshAccessToken(nullptr, true))
        result = request();
    return result;
}

bool CloudRevision(const std::string& revision) {
    if (revision.size() != 87 || revision.front() != '"' || revision.back() != '"' ||
        revision[21] != '-')
        return false;
    for (std::size_t i = 1; i <= 20; ++i)
        if (revision[i] < '0' || revision[i] > '9')
            return false;
    for (std::size_t i = 22; i < 86; ++i)
        if (!((revision[i] >= '0' && revision[i] <= '9') ||
              (revision[i] >= 'a' && revision[i] <= 'f')))
            return false;
    return true;
}

bool CloudVerified(const CloudReply& r) {
    return r.status == 200 && r.body.size() <= CloudLimit && CloudRevision(r.etag) &&
           r.hash == Common::HexToString(Sha256(r.body), false) &&
           r.etag.substr(22, 64) == r.hash;
}

std::string CloudError(int status) {
    switch (status) {
    case 0: return "NexDen Cloud is unavailable. Local saves are unchanged.";
    case 401: return "Cloud authorization unavailable. Check your Nextendo login.";
    case 403: return "Your Nextendo account is not permitted to use NexDen Cloud.";
    case 404: return "No cloud backup exists for this title.";
    case 412: return "Cloud version changed. Nothing was overwritten; retry after checking the other device.";
    case 413: return "Save exceeds the 64 MiB limit.";
    case 507: return "Cloud storage quota reached.";
    default: return fmt::format("NexDen Cloud request failed (HTTP {}).", status);
    }
}
} // namespace

std::string CloudSaveDirectory(const std::string& title, const fs::path& input_dir, bool restore,
                               const std::function<bool()>& game_stopped) {
    static std::mutex cloud_save_mutex;
    std::unique_lock lock{cloud_save_mutex, std::try_to_lock};
    if (!lock.owns_lock())
        return "Another cloud operation is running.";
    if (!IsClientConfigured() || !Common::NextendoAccount::IsLinked() || !CloudTitle(title))
        return "Sign in to Nextendo first.";
    if (!game_stopped())
        return "Stop emulation before using Cloud Saves.";
    const auto generation = Common::NextendoAccount::GetGeneration();
    try {
        auto dir = input_dir.lexically_normal();
        while (dir.filename().empty() && dir.has_parent_path() && dir != dir.parent_path())
            dir = dir.parent_path();
        auto base = dir.filename().string();
        if (base == "0")
            base = dir.parent_path().filename().string();
        std::transform(base.begin(), base.end(), base.begin(), [](unsigned char c) {
            return static_cast<char>(std::toupper(c));
        });
        if (!dir.is_absolute() || base != title)
            return "Unsupported save location. No files were changed.";
        auto status = fs::symlink_status(dir);
        if (fs::exists(status) && !fs::is_directory(status))
            return "Unsafe save directory. No files were changed.";
        if (!restore) {
            auto archive = CloudPack(dir, title);
            auto remote = CloudRequest(title, nullptr, {}, generation, true);
            if (remote.status != 404 && remote.status != 200)
                return CloudError(remote.status);
            if (remote.status == 200 && !CloudVerified(remote))
                return "Invalid cloud checksum or revision. Nothing was uploaded.";
            if (remote.status == 200 && remote.body == archive)
                return "Cloud backup is already up to date.";
            if (!game_stopped() || Common::NextendoAccount::GetGeneration() != generation)
                return "Account or game state changed. Nothing was uploaded.";
            auto result = CloudRequest(title, &archive, remote.status == 200 ? remote.etag : "",
                                       generation, false);
            if (result.status == 201 || result.status == 200)
                return "Cloud backup saved. Previous cloud versions are retained.";
            return CloudError(result.status);
        }
        auto remote = CloudRequest(title, nullptr, {}, generation, true);
        if (remote.status != 200)
            return CloudError(remote.status);
        if (!CloudVerified(remote))
            return "Invalid cloud checksum or revision. Local saves are unchanged.";
        if (!game_stopped() || Common::NextendoAccount::GetGeneration() != generation)
            return "Account or game state changed. Local saves are unchanged.";
        fs::create_directories(dir.parent_path());
        std::array<u8, 16> random{};
        if (RAND_bytes(random.data(), static_cast<int>(random.size())) != 1)
            return "Could not create secure staging directory.";
        auto suffix = Common::HexToString(random, false);
        auto stage = dir.parent_path() / (".nexden-stage-" + suffix);
        auto backup = dir.parent_path() / (".nexden-backup-" + title + "-" + suffix);
        if (!fs::create_directory(stage))
            return "Could not create staging directory.";
        struct Cleanup {
            fs::path path;
            ~Cleanup() { std::error_code e; fs::remove_all(path, e); }
        } cleanup{stage};
        CloudUnpack(remote.body, stage, title);
        if (!game_stopped() || Common::NextendoAccount::GetGeneration() != generation)
            return "Account or game state changed. Local saves are unchanged.";
        bool had_local = fs::exists(dir);
        if (had_local) {
            if (!fs::is_directory(fs::symlink_status(dir)) || fs::exists(backup))
                return "Unsafe local backup destination. No files were changed.";
            fs::rename(dir, backup);
        }
        std::error_code install_error;
        fs::rename(stage, dir, install_error);
        if (install_error) {
            if (had_local) {
                std::error_code rollback;
                fs::rename(backup, dir, rollback);
                if (rollback)
                    return "Restore failed. Original save preserved at " + backup.string();
            }
            return "Restore failed. Local save was not replaced.";
        }
        if (had_local)
            return "Cloud save restored. Previous local save kept at " + backup.string();
        return "Cloud save restored.";
    } catch (const std::exception&) {
        return "Cloud save operation failed (invalid archive, unsafe path or filesystem error).";
    }
}
