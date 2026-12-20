use minify_vpk::md5::{digest, Md5};

fn hex(bytes: [u8; 16]) -> String {
    bytes.iter().map(|b| format!("{b:02x}")).collect()
}

#[test]
fn rfc_1321_vectors() {
    for (input, expected) in [
        ("", "d41d8cd98f00b204e9800998ecf8427e"),
        ("abc", "900150983cd24fb0d6963f7d28e17f72"),
        ("message digest", "f96b697d7cb7938d525a2f31aaf161d0"),
    ] {
        assert_eq!(hex(digest(input.as_bytes())), expected);
    }
}

#[test]
fn padding_boundaries_and_incremental_updates() {
    // Independent reference values for repeated ASCII 'a'.
    for (size, expected) in [
        (55, "ef1772b6dff9a122358552954ad0df65"),
        (56, "3b0c8ac703f828b04c6c197006d17218"),
        (63, "b06521f39153d618550606be297466d5"),
        (64, "014842d480b571495a4a0363793f7367"),
        (119, "8a7bd0732ed6a28ce75f6dabc90e1613"),
        (120, "5f61c0ccad4cac44c75ff505e1f1e537"),
    ] {
        let data = vec![b'a'; size];
        assert_eq!(hex(digest(&data)), expected);
        for step in [1, 7, 63, 64, 65] {
            let mut hash = Md5::new();
            for block in data.chunks(step) {
                hash.update(block);
            }
            assert_eq!(hex(hash.finish()), expected);
        }
    }
}
