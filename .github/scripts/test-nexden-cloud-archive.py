#!/usr/bin/env python3
"""Exercise the actual portable archive code without emulator dependencies."""
import pathlib
import subprocess
import tempfile

source = pathlib.Path(__file__).with_name("nexden-cloud-save.inc").read_text()
archive = source.split("CloudReply CloudRequest(", 1)[0]
assert "void CloudUnpack" in archive
harness = r'''
#include <algorithm>
#include <cstdint>
#include <filesystem>
#include <fstream>
#include <mutex>
#include <set>
#include <stdexcept>
#include <string>
#include <string_view>
#include <utility>
#include <vector>
#include <iostream>
'''
harness += archive + r'''
} // namespace
void require(bool condition) {
    if (!condition) throw std::runtime_error("archive assertion failed");
}
int main(int argc, char** argv) {
    require(argc == 2);
    fs::path root{argv[1]};
    auto src = root / "src", dest = root / "dest";
    fs::create_directories(src / "nested");
    fs::create_directory(src / "empty");
    fs::create_directory(dest);
    { std::ofstream f(src / "nested" / "data", std::ios::binary); f.write("a\0b",3); }
    { std::ofstream f(src / "zero", std::ios::binary); }
    const std::string title = "0100AABBCCDDEEFF";
    require(CloudTitle(title));
    require(CloudPlan(false,false,true) == CloudLaunchPlan::Unchanged);
    require(CloudPlan(true,false,false) == CloudLaunchPlan::Upload);
    require(CloudPlan(false,true,false) == CloudLaunchPlan::Restore);
    require(CloudPlan(true,true,true) == CloudLaunchPlan::Unchanged);
    require(CloudPlan(true,true,false) == CloudLaunchPlan::Conflict);
    require(!CloudUploadRequired("same","same"));
    require(!CloudUploadRequired("old",""));
    require(CloudUploadRequired("old","new"));
    require(CloudUploadRequired("","first"));
    require(!CloudTitle("../bad"));
    require(!CloudPath("../outside"));
    require(!CloudPath("dir/../outside"));
    require(!CloudPath("/absolute"));
    require(!CloudPath("a\\b"));
    require(!CloudPath("a//b"));
    require(!CloudPath("a/./b"));
    require(!CloudPath("a/"));
    require(!CloudPath("C:/absolute"));
    auto bytes = CloudPack(src, title);
    CloudUnpack(bytes, dest, title);
    require(fs::is_directory(dest / "empty"));
    require(CloudPack(dest,title) == bytes);
    auto reject = [&](const std::string& data, const std::string& id) {
        auto bad = root / "bad";
        fs::remove_all(bad);
        fs::create_directory(bad);
        bool failed = false;
        try { CloudUnpack(data,bad,id); } catch (const std::exception&) { failed=true; }
        require(failed);
        require(!fs::exists(root / "outside"));
    };
    reject(bytes, "0100AABBCCDDEE00");
    reject(bytes.substr(0,bytes.size()-1),title);
    std::string traversal = std::string{CloudMagic}+title;
    traversal += 'F';
    CloudU32(traversal, 10);
    CloudU32(traversal, 1);
    traversal += "../outside";
    traversal += 'x';
    reject(traversal,title);
    reject(bytes + bytes.substr(CloudMagic.size()+title.size()),title);
    fs::create_symlink(src / "nested" / "data", src / "link");
    bool symlink_rejected=false;
    try { (void)CloudPack(src,title); } catch (const std::exception&) { symlink_rejected=true; }
    require(symlink_rejected);
    std::cout << "Cloud archive and automatic sync decision tests passed\n";
}
'''
with tempfile.TemporaryDirectory() as work:
    p = pathlib.Path(work)
    (p / "test.cpp").write_text(harness)
    subprocess.run(["g++", "-std=c++20", "-Wall", "-Wextra", "-Werror", str(p / "test.cpp"), "-o", str(p / "test")], check=True)
    subprocess.run([str(p / "test"), work], check=True)
