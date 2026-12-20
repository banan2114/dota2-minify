mod common;

use minify_vpk::{Pak, PakBuilder};
use std::fs;

#[test]
fn roundtrip_and_chunks() {
    let tmp = common::Temp::new();
    let source = tmp.0.join("source");
    fs::write(&source, b"file data").unwrap();
    let mut builder = PakBuilder::new();
    builder.add_bytes("empty", b"").unwrap();
    builder.add_bytes("nested/файл.txt", b"hello").unwrap();
    builder.add_file("root.bin", &source).unwrap();
    for chunks in [None, Some(10)] {
        let name = if chunks.is_some() {
            "chunked_dir.vpk"
        } else {
            "single.vpk"
        };
        let path = tmp.0.join(name);
        builder.write(&path, chunks).unwrap();
        let pak = Pak::open(&path).unwrap();
        assert_eq!(pak.entries().count(), 3);
        for (name, data, crc) in [
            ("empty", &b""[..], 0),
            ("nested/файл.txt", &b"hello"[..], 0x3610a686),
            ("root.bin", &b"file data"[..], 0x5f8dec13),
        ] {
            let entry = pak.entries().find(|e| e.path == name).unwrap();
            assert_eq!(entry.crc32, crc);
            let mut out = Vec::new();
            pak.read_entry(name, &mut out).unwrap();
            assert_eq!(out, data);
        }
        if chunks.is_some() {
            let mut indices: Vec<_> = pak.entries().map(|e| e.archive_index).collect();
            indices.sort();
            indices.dedup();
            assert_eq!(indices, vec![0, 1]);
            assert!(tmp.0.join("chunked_000.vpk").exists());
            assert!(tmp.0.join("chunked_001.vpk").exists());
        } else {
            assert!(pak.entries().all(|e| e.archive_index == 0x7fff));
        }
        let target = tmp.0.join(if chunks.is_some() { "out2" } else { "out1" });
        assert_eq!(Pak::extract_all(&path, &target, |_| true).unwrap(), 3);
        assert_eq!(fs::read(target.join("nested/файл.txt")).unwrap(), b"hello");
        assert_eq!(fs::read(target.join("root.bin")).unwrap(), b"file data");
        assert_eq!(fs::read(target.join("empty")).unwrap(), b"");
    }
}

#[test]
fn invalid_paths_and_chunk_sizes_fail() {
    let tmp = common::Temp::new();
    let mut builder = PakBuilder::new();
    for path in ["../bad", "/absolute", "\\absolute", "C:/bad", "a/../bad"] {
        assert!(builder.add_bytes(path, b"x").is_err());
    }
    builder.add_bytes("file", b"123").unwrap();
    assert!(builder.write(tmp.0.join("zero.vpk"), Some(0)).is_err());
    assert!(builder.write(tmp.0.join("small.vpk"), Some(2)).is_err());
    assert!(!tmp.0.join("small.vpk").exists());
}

#[test]
fn cli_create_list_extract() {
    let tmp = common::Temp::new();
    let source = tmp.0.join("input");
    fs::create_dir(&source).unwrap();
    fs::write(source.join("a.txt"), b"hello").unwrap();
    let pak = tmp.0.join("cli.vpk");
    let exe = env!("CARGO_BIN_EXE_minify-vpk");
    let create = std::process::Command::new(exe)
        .arg("create")
        .arg(&source)
        .arg(&pak)
        .output()
        .unwrap();
    assert!(create.status.success());
    let list = std::process::Command::new(exe)
        .arg("list")
        .arg(&pak)
        .arg("--json")
        .output()
        .unwrap();
    assert!(list.status.success());
    assert_eq!(
        String::from_utf8(list.stdout).unwrap(),
        "[{\"path\":\"a.txt\",\"size\":5,\"crc32\":\"3610a686\",\"archive\":32767,\"offset\":0}]\n"
    );
    let target = tmp.0.join("output");
    let extract = std::process::Command::new(exe)
        .arg("extract")
        .arg(&pak)
        .arg(&target)
        .output()
        .unwrap();
    assert!(extract.status.success());
    assert_eq!(fs::read(target.join("a.txt")).unwrap(), b"hello");
    let error = std::process::Command::new(exe)
        .arg("unknown")
        .output()
        .unwrap();
    assert_eq!(error.status.code(), Some(1));
    assert_eq!(String::from_utf8(error.stderr).unwrap().lines().count(), 1);
}
