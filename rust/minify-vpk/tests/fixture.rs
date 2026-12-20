mod common;

use minify_vpk::Pak;
use std::fs;

const FIXTURE: &str = "NBKqVQIAAAA7AAAAFgAAAAAAAAAwAAAAAAAAAHR4dABhAGIAqgYI9wAA/38AAAAADQAAAP//AABiaW4AYy9kAGUA6r1M8wAA/38NAAAACQAAAP//AAAAaGVsbG8gbWluaWZ5CkJJTkFSWQABAh6HU9T+Q2YvbVcOVUD4XHjUHYzZjwCyBOmACZjs+EJ+bV5dnVVgwatjyReM2LBGNQ==";

fn decode(s: &str) -> Vec<u8> {
    let alphabet = b"ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    let mut bits = 0u32;
    let mut count = 0;
    let mut out = Vec::new();
    for c in s.bytes().take_while(|c| *c != b'=') {
        let n = alphabet.iter().position(|v| *v == c).unwrap();
        bits = (bits << 6) | n as u32;
        count += 6;
        if count >= 8 {
            count -= 8;
            out.push((bits >> count) as u8);
        }
    }
    out
}

#[test]
fn fixture_fields_and_contents() {
    let tmp = common::Temp::new();
    let file = tmp.0.join("fixture.vpk");
    let bytes = decode(FIXTURE);
    assert_eq!(bytes.len(), 157);
    assert_eq!(minify_vpk::md5::digest(&bytes[28..87]), bytes[109..125]);
    assert_eq!(minify_vpk::md5::digest(b""), bytes[125..141]);
    assert_eq!(minify_vpk::md5::digest(&bytes[..141]), bytes[141..157]);
    assert_eq!(&bytes[8..12], &59u32.to_le_bytes());
    fs::write(&file, bytes).unwrap();
    let pak = Pak::open(file).unwrap();
    pak.verify_self_hashes().unwrap();
    assert_eq!(pak.version(), 2);
    assert_eq!(pak.data_start(), 87);
    let entries: Vec<_> = pak.entries().collect();
    assert_eq!(entries.len(), 2);
    let expected = [
        (
            "a/b.txt",
            0xf70806aa,
            0,
            0x7fff,
            0,
            13,
            &b"hello minify\n"[..],
        ),
        (
            "c/d/e.bin",
            0xf34cbdea,
            0,
            0x7fff,
            13,
            9,
            &b"BINARY\x00\x01\x02"[..],
        ),
    ];
    for (entry, (path, crc, preload, archive, offset, length, content)) in
        entries.iter().zip(expected)
    {
        assert_eq!(entry.path, path);
        assert_eq!(entry.crc32, crc);
        assert_eq!(entry.preload, preload);
        assert_eq!(entry.archive_index, archive);
        assert_eq!(entry.offset, offset);
        assert_eq!(entry.length, length);
        assert_eq!(entry.size(), content.len() as u64);
        let mut actual = Vec::new();
        pak.read_entry(path, &mut actual).unwrap();
        assert_eq!(actual, content);
    }
}

#[test]
fn truncated_fixture_is_rejected() {
    let tmp = common::Temp::new();
    let bytes = decode(FIXTURE);
    for size in [30, 87, 150] {
        let file = tmp.0.join(format!("truncated-{size}.vpk"));
        fs::write(&file, &bytes[..size]).unwrap();
        assert!(Pak::open(file).is_err());
    }
}

#[test]
fn traversal_is_rejected_before_extraction() {
    let tmp = common::Temp::new();
    let tree = b"txt\0 \0../../evil\0";
    let mut full_tree = tree.to_vec();
    full_tree.extend_from_slice(&0u32.to_le_bytes());
    full_tree.extend_from_slice(&0u16.to_le_bytes());
    full_tree.extend_from_slice(&0x7fffu16.to_le_bytes());
    full_tree.extend_from_slice(&0u32.to_le_bytes());
    full_tree.extend_from_slice(&0u32.to_le_bytes());
    full_tree.extend_from_slice(&0xffffu16.to_le_bytes());
    full_tree.extend_from_slice(&[0, 0, 0]);
    let mut bytes = Vec::new();
    for n in [0x55aa1234u32, 1, full_tree.len() as u32] {
        bytes.extend_from_slice(&n.to_le_bytes());
    }
    bytes.extend_from_slice(&full_tree);
    let file = tmp.0.join("bad.vpk");
    fs::write(&file, bytes).unwrap();
    let target = tmp.0.join("out");
    assert!(Pak::extract_all(file, &target, |_| true).is_err());
    assert!(!target.exists());
    assert!(!tmp.0.join("evil.txt").exists());
}

#[test]
fn v1_preload_and_crc_validation() {
    let tmp = common::Temp::new();
    let path = tmp.0.join("preload.vpk");
    // CRC-32 IEEE of "hello" is 3610a686.
    let mut tree = b"txt\0 \0file\0".to_vec();
    tree.extend_from_slice(&0x3610a686u32.to_le_bytes());
    tree.extend_from_slice(&2u16.to_le_bytes());
    tree.extend_from_slice(&0x7fffu16.to_le_bytes());
    tree.extend_from_slice(&0u32.to_le_bytes());
    tree.extend_from_slice(&3u32.to_le_bytes());
    tree.extend_from_slice(&0xffffu16.to_le_bytes());
    tree.extend_from_slice(b"he\0\0\0");
    let mut bytes = Vec::new();
    for n in [0x55aa1234u32, 1, tree.len() as u32] {
        bytes.extend_from_slice(&n.to_le_bytes());
    }
    bytes.extend_from_slice(&tree);
    bytes.extend_from_slice(b"llo");
    fs::write(&path, &bytes).unwrap();
    let pak = Pak::open(&path).unwrap();
    assert_eq!(pak.version(), 1);
    let mut out = Vec::new();
    pak.read_entry("file.txt", &mut out).unwrap();
    assert_eq!(out, b"hello");
    *bytes.last_mut().unwrap() = b'x';
    fs::write(&path, bytes).unwrap();
    assert!(pak.read_entry("file.txt", &mut Vec::new()).is_err());
}
