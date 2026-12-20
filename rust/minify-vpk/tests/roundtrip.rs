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
        pak.verify_self_hashes().unwrap();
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

#[test]
fn self_hash_section_and_repeat_extraction() {
    let tmp = common::Temp::new();
    let path = tmp.0.join("hashes.vpk");
    let mut builder = PakBuilder::new();
    builder.add_bytes("a.txt", b"hello").unwrap();
    builder.write(&path, None).unwrap();
    let bytes = fs::read(&path).unwrap();
    assert_eq!(u32::from_le_bytes(bytes[20..24].try_into().unwrap()), 48);
    let tree_size = u32::from_le_bytes(bytes[8..12].try_into().unwrap()) as usize;
    let data_size = u32::from_le_bytes(bytes[12..16].try_into().unwrap()) as usize;
    let start = 28 + tree_size + data_size;
    Pak::open(&path).unwrap().verify_self_hashes().unwrap();
    assert_eq!(
        minify_vpk::md5::digest(&bytes[28..28 + tree_size]),
        bytes[start..start + 16]
    );
    assert_eq!(
        minify_vpk::md5::digest(&bytes[..start + 32]),
        bytes[start + 32..start + 48]
    );
    assert_eq!(bytes.len(), start + 48);
    assert_eq!(
        &bytes[start + 16..start + 32],
        &[
            0xd4, 0x1d, 0x8c, 0xd9, 0x8f, 0x00, 0xb2, 0x04, 0xe9, 0x80, 0x09, 0x98, 0xec, 0xf8,
            0x42, 0x7e,
        ]
    );
    let target = tmp.0.join("out");
    assert_eq!(Pak::extract_all(&path, &target, |_| true).unwrap(), 1);
    fs::write(target.join("a.txt"), b"local").unwrap();
    assert_eq!(Pak::extract_all(&path, &target, |_| true).unwrap(), 0);
    assert_eq!(fs::read(target.join("a.txt")).unwrap(), b"local");
    let result = std::process::Command::new(env!("CARGO_BIN_EXE_minify-vpk"))
        .arg("extract")
        .arg(&path)
        .arg(&target)
        .arg("--force")
        .output()
        .unwrap();
    assert!(result.status.success());
    assert_eq!(fs::read(target.join("a.txt")).unwrap(), b"hello");
}

#[test]
fn corrupt_archive_does_not_replace_existing_file() {
    let tmp = common::Temp::new();
    let path = tmp.0.join("corrupt.vpk");
    let mut builder = PakBuilder::new();
    builder.add_bytes("a.txt", b"hello").unwrap();
    builder.write(&path, None).unwrap();
    let mut bytes = fs::read(&path).unwrap();
    let tree_size = u32::from_le_bytes(bytes[8..12].try_into().unwrap()) as usize;
    bytes[28 + tree_size] ^= 1;
    fs::write(&path, bytes).unwrap();
    let pak = Pak::open(&path).unwrap();
    assert!(pak.verify_self_hashes().is_err());
    let target = tmp.0.join("out");
    fs::create_dir(&target).unwrap();
    fs::write(target.join("a.txt"), b"local").unwrap();
    assert!(Pak::extract_all_with_force(&path, &target, |_| true, true).is_err());
    assert_eq!(fs::read(target.join("a.txt")).unwrap(), b"local");
    assert_eq!(fs::read_dir(target).unwrap().count(), 1);
}
