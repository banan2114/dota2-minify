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
    builder.write(tmp.0.join("small.vpk"), Some(2)).unwrap();
}

fn check_chunk_hashes(path: &std::path::Path, chunks: &[(u16, Vec<u8>)]) {
    let bytes = fs::read(path).unwrap();
    let word = |offset| u32::from_le_bytes(bytes[offset..offset + 4].try_into().unwrap()) as usize;
    let start = 28 + word(8) + word(12);
    let size = word(16);
    assert_eq!(size % 28, 0);
    let mut records = bytes[start..start + size].as_chunks::<28>().0.iter();
    for (index, data) in chunks {
        let actual = if *index == 0x7fff {
            let tree_size = word(8);
            bytes[28 + tree_size..28 + tree_size + word(12)].to_vec()
        } else {
            let stem = path.file_stem().unwrap().to_str().unwrap();
            let stem = stem.strip_suffix("_dir").unwrap_or(stem);
            fs::read(path.with_file_name(format!("{stem}_{index:03}.vpk"))).unwrap()
        };
        assert_eq!(&actual, data);
        for (block_index, block) in actual.chunks(1024 * 1024).enumerate() {
            let record = records.next().unwrap();
            assert_eq!(u16::from_le_bytes(record[0..2].try_into().unwrap()), *index);
            assert_eq!(&record[2..4], &[0, 0]);
            assert_eq!(
                u32::from_le_bytes(record[4..8].try_into().unwrap()) as usize,
                block_index * 1024 * 1024
            );
            assert_eq!(
                u32::from_le_bytes(record[8..12].try_into().unwrap()) as usize,
                block.len()
            );
            assert_eq!(&record[12..28], &minify_vpk::md5::digest(block));
        }
    }
    assert!(records.next().is_none());
    Pak::open(path).unwrap().verify_self_hashes().unwrap();
}

#[test]
fn chunk_hashes_and_oversized_files() {
    let tmp = common::Temp::new();
    let mut builder = PakBuilder::new();
    builder.add_bytes("a", &[1; 170]).unwrap();
    builder.add_bytes("b", &[2; 180]).unwrap();
    builder.add_bytes("c", &[3; 120]).unwrap();
    let path = tmp.0.join("blocks_dir.vpk");
    builder.write(&path, Some(300)).unwrap();
    let mut second = vec![2; 180];
    second.extend(vec![3; 120]);
    check_chunk_hashes(&path, &[(0, vec![1; 170]), (1, second)]);

    let mut big = PakBuilder::new();
    big.add_bytes("a", &vec![4; 500]).unwrap();
    big.add_bytes("b", &vec![5; 500]).unwrap();
    let path = tmp.0.join("big_dir.vpk");
    big.write(&path, Some(1)).unwrap();
    check_chunk_hashes(&path, &[(0, vec![4; 500]), (1, vec![5; 500])]);
    let pak = Pak::open(path).unwrap();
    for (name, expected) in [("a", vec![4; 500]), ("b", vec![5; 500])] {
        let mut data = Vec::new();
        pak.read_entry(name, &mut data).unwrap();
        assert_eq!(data, expected);
    }
}

#[test]
fn hash_blocks_cross_file_boundaries() {
    let tmp = common::Temp::new();
    let mut builder = PakBuilder::new();
    let first = vec![7; 1024 * 1024 - 10];
    let second = vec![8; 100];
    builder.add_bytes("a", &first).unwrap();
    builder.add_bytes("b", &second).unwrap();
    let mut data = first.clone();
    data.extend(second);
    // Data embedded in the directory file has no chunk table of its own.
    let embedded = tmp.0.join("embedded.vpk");
    builder.write(&embedded, None).unwrap();
    let bytes = fs::read(&embedded).unwrap();
    assert_eq!(u32::from_le_bytes(bytes[16..20].try_into().unwrap()), 0);
    let mut read = Vec::new();
    Pak::open(&embedded)
        .unwrap()
        .read_entry("a", &mut read)
        .unwrap();
    assert_eq!(read, first);
    let external = tmp.0.join("external_dir.vpk");
    builder.write(&external, Some(2_000_000)).unwrap();
    check_chunk_hashes(&external, &[(0, data)]);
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
    let chunk_size = u32::from_le_bytes(bytes[16..20].try_into().unwrap()) as usize;
    let chunk_start = 28 + tree_size + data_size;
    let start = chunk_start + chunk_size;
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
        &minify_vpk::md5::digest(&bytes[chunk_start..start])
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

#[test]
fn cli_only_is_exact_and_checks_missing_before_writing() {
    let tmp = common::Temp::new();
    let path = tmp.0.join("select.vpk");
    let mut builder = PakBuilder::new();
    for name in ["a.txt", "dir/b.txt", "c.txt"] {
        builder.add_bytes(name, name.as_bytes()).unwrap();
    }
    builder.write(&path, None).unwrap();
    let exe = env!("CARGO_BIN_EXE_minify-vpk");
    let target = tmp.0.join("out");
    let result = std::process::Command::new(exe)
        .arg("extract")
        .arg(&path)
        .arg(&target)
        .args(["--only", "dir/b.txt", "--only", "c.txt"])
        .output()
        .unwrap();
    assert!(result.status.success());
    assert!(!target.join("a.txt").exists());
    assert_eq!(fs::read(target.join("dir/b.txt")).unwrap(), b"dir/b.txt");
    assert_eq!(fs::read(target.join("c.txt")).unwrap(), b"c.txt");
    let missing_target = tmp.0.join("missing");
    let result = std::process::Command::new(exe)
        .arg("extract")
        .arg(&path)
        .arg(&missing_target)
        .args([
            "--only",
            "a.txt",
            "--only",
            "A.txt",
            "--only",
            "dir/./b.txt",
        ])
        .output()
        .unwrap();
    assert!(!result.status.success());
    assert!(!missing_target.exists());
    let stderr = String::from_utf8(result.stderr).unwrap();
    assert_eq!(stderr.lines().count(), 1);
    assert!(stderr.contains("A.txt") && stderr.contains("dir/./b.txt"));
}

#[test]
fn forced_create_removes_only_stale_chunks_in_sorted_layout() {
    let tmp = common::Temp::new();
    let input = tmp.0.join("input");
    fs::create_dir(&input).unwrap();
    for name in ["e", "c", "a", "d", "b"] {
        fs::write(input.join(name), name.repeat(4)).unwrap();
    }
    let path = tmp.0.join("pak66_dir.vpk");
    let exe = env!("CARGO_BIN_EXE_minify-vpk");
    let create = || {
        std::process::Command::new(exe)
            .arg("create")
            .arg(&input)
            .arg(&path)
            .args(["--chunk-size", "4", "--force"])
            .output()
            .unwrap()
    };
    assert!(create().status.success());
    let pak = Pak::open(&path).unwrap();
    for (index, name) in ["a", "b", "c", "d", "e"].iter().enumerate() {
        let entry = pak.entries().find(|e| e.path == *name).unwrap();
        assert_eq!(usize::from(entry.archive_index), index);
        assert_eq!(entry.offset, 0);
        assert_eq!(
            fs::metadata(tmp.0.join(format!("pak66_{index:03}.vpk")))
                .unwrap()
                .len(),
            4
        );
    }
    fs::write(tmp.0.join("pak66_notes.vpk"), b"keep").unwrap();
    fs::write(tmp.0.join("other_004.vpk"), b"keep").unwrap();
    fs::remove_file(input.join("d")).unwrap();
    fs::remove_file(input.join("e")).unwrap();
    assert!(create().status.success());
    let pak = Pak::open(&path).unwrap();
    pak.verify_self_hashes().unwrap();
    assert_eq!(pak.entries().count(), 3);
    assert!(!tmp.0.join("pak66_003.vpk").exists());
    assert!(!tmp.0.join("pak66_004.vpk").exists());
    assert!(tmp.0.join("pak66_notes.vpk").exists());
    assert!(tmp.0.join("other_004.vpk").exists());
    assert!(!std::process::Command::new(exe)
        .arg("create")
        .arg(&input)
        .arg(&path)
        .args(["--chunk-size", "4"])
        .output()
        .unwrap()
        .status
        .success());
}

#[test]
fn failed_forced_build_keeps_previous_archive() {
    let tmp = common::Temp::new();
    let path = tmp.0.join("pak_dir.vpk");
    let mut original = PakBuilder::new();
    original.add_bytes("old.txt", b"old").unwrap();
    original.write(&path, Some(3)).unwrap();
    let mut replacement = PakBuilder::new();
    replacement.add_bytes("too-large.txt", b"1234").unwrap();
    assert!(replacement.write_with_force(&path, Some(0), true).is_err());
    let pak = Pak::open(&path).unwrap();
    pak.verify_self_hashes().unwrap();
    let mut data = Vec::new();
    pak.read_entry("old.txt", &mut data).unwrap();
    assert_eq!(data, b"old");
    assert!(tmp.0.join("pak_000.vpk").exists());
}

#[test]
fn chunk_offsets_follow_path_order_across_extensions() {
    let tmp = common::Temp::new();
    let path = tmp.0.join("ordered_dir.vpk");
    let mut builder = PakBuilder::new();
    for (name, data) in [
        ("z.bin", b"zz"),
        ("b.txt", b"bb"),
        ("a.bin", b"aa"),
        ("c.bin", b"cc"),
    ] {
        builder.add_bytes(name, data).unwrap();
    }
    builder.write(&path, Some(4)).unwrap();
    let pak = Pak::open(path).unwrap();
    for (name, index, offset) in [
        ("a.bin", 0, 0),
        ("b.txt", 0, 2),
        ("c.bin", 1, 0),
        ("z.bin", 1, 2),
    ] {
        let entry = pak.entries().find(|e| e.path == name).unwrap();
        assert_eq!((entry.archive_index, entry.offset), (index, offset));
    }
    for index in 0..2 {
        assert_eq!(
            fs::metadata(tmp.0.join(format!("ordered_{index:03}.vpk")))
                .unwrap()
                .len(),
            4
        );
    }
}

#[test]
fn an_open_pak_extracts_the_entries_it_was_asked_for() {
    let tmp = common::Temp::new();
    let mut builder = PakBuilder::new();
    builder.add_bytes("a.txt", b"a").unwrap();
    builder.add_bytes("nested/b.txt", b"b").unwrap();
    let path = tmp.0.join("open.vpk");
    builder.write(&path, None).unwrap();

    // The helper checks the paths it was given against the archive, then extracts from the
    // same open archive instead of reading its index a second time.
    let pak = Pak::open(&path).unwrap();
    let target = tmp.0.join("selected");
    let count = pak
        .extract_into(&target, |name| name == "nested/b.txt", false)
        .unwrap();

    assert_eq!(count, 1);
    assert_eq!(fs::read(target.join("nested/b.txt")).unwrap(), b"b");
    assert!(!target.join("a.txt").exists());
}

#[test]
fn cli_extract_only_writes_the_named_entries() {
    let tmp = common::Temp::new();
    let mut builder = PakBuilder::new();
    builder.add_bytes("a.txt", b"a").unwrap();
    builder.add_bytes("nested/b.txt", b"b").unwrap();
    let pak = tmp.0.join("only.vpk");
    builder.write(&pak, None).unwrap();
    let exe = env!("CARGO_BIN_EXE_minify-vpk");

    let target = tmp.0.join("only-out");
    let extract = std::process::Command::new(exe)
        .arg("extract")
        .arg(&pak)
        .arg(&target)
        .arg("--only")
        .arg("nested/b.txt")
        .output()
        .unwrap();

    assert!(extract.status.success());
    assert_eq!(fs::read(target.join("nested/b.txt")).unwrap(), b"b");
    assert!(!target.join("a.txt").exists());

    let missing = std::process::Command::new(exe)
        .arg("extract")
        .arg(&pak)
        .arg(tmp.0.join("missing-out"))
        .arg("--only")
        .arg("nope.txt")
        .output()
        .unwrap();

    assert_eq!(missing.status.code(), Some(1));
    assert!(String::from_utf8(missing.stderr)
        .unwrap()
        .contains("missing entries"));
}

#[test]
fn crc_matches_the_reference_on_long_inputs() {
    // A bitwise CRC32 written out longhand. The writer checksums eight bytes at a time
    // through eight tables, and the tables have to agree with this on data longer than
    // one step - the short inputs above would not catch a misderived table.
    fn slow_crc(data: &[u8]) -> u32 {
        let mut crc = !0_u32;
        for &byte in data {
            crc ^= u32::from(byte);
            for _ in 0..8 {
                crc = (crc >> 1) ^ (0xedb88320 & 0u32.wrapping_sub(crc & 1));
            }
        }
        !crc
    }
    let data: Vec<u8> = (0..4096_u32).map(|i| ((i * 31 + 7) % 251) as u8).collect();
    let tmp = common::Temp::new();
    let mut builder = PakBuilder::new();
    builder.add_bytes("blob.bin", &data).unwrap();
    builder.add_bytes("names/blob.bin", &data[..100]).unwrap();
    // Both writers: the unchunked one checksums ahead of the write, the chunked one
    // streams the data out and patches the tree it reserved with what it computed.
    for chunks in [None, Some(1024)] {
        let name = if chunks.is_some() {
            "blob_chunked_dir.vpk"
        } else {
            "blob_dir.vpk"
        };
        let path = tmp.0.join(name);
        builder.write(&path, chunks).unwrap();
        let pak = Pak::open(&path).unwrap();
        pak.verify_self_hashes().unwrap();
        let entry = pak.entries().find(|e| e.path == "blob.bin").unwrap();
        assert_eq!(entry.crc32, slow_crc(&data));
        let other = pak.entries().find(|e| e.path == "names/blob.bin").unwrap();
        assert_eq!(other.crc32, slow_crc(&data[..100]));
        let mut out = Vec::new();
        pak.read_entry("blob.bin", &mut out).unwrap();
        assert_eq!(out, data);
    }
}
