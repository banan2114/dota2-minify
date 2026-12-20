use minify_vpk::{Error, Pak, PakBuilder, Result};
use std::collections::BTreeSet;
use std::fs;
use std::io::{self, Write};
use std::path::Path;

fn invalid(message: &str) -> Error {
    Error::Invalid(message.to_owned())
}

fn json_string(s: &str) -> String {
    let mut out = String::from("\"");
    for c in s.chars() {
        match c {
            '"' => out.push_str("\\\""),
            '\\' => out.push_str("\\\\"),
            c if c < ' ' => {
                use std::fmt::Write as _;
                let _ = write!(out, "\\u{:04x}", u32::from(c));
            }
            c => out.push(c),
        }
    }
    out.push('"');
    out
}

fn collect(builder: &mut PakBuilder, root: &Path, dir: &Path) -> Result<()> {
    for item in fs::read_dir(dir)? {
        let item = item?;
        let kind = item.file_type()?;
        let path = item.path();
        if kind.is_symlink() {
            return Err(invalid("symlinks are not supported"));
        }
        if kind.is_dir() {
            collect(builder, root, &path)?;
        } else if kind.is_file() {
            let relative = path
                .strip_prefix(root)
                .map_err(|_| invalid("invalid source path"))?;
            let mut parts = Vec::new();
            for part in relative.components() {
                parts.push(
                    part.as_os_str()
                        .to_str()
                        .ok_or_else(|| invalid("non-UTF-8 filename"))?,
                );
            }
            builder.add_file(&parts.join("/"), path)?;
        } else {
            return Err(invalid("source is not a regular file"));
        }
    }
    Ok(())
}

fn extract(path: &str, dir: &str, mut options: &[&str]) -> Result<()> {
    let mut force = false;
    let mut only = BTreeSet::new();
    while let Some((option, rest)) = options.split_first() {
        options = rest;
        match *option {
            "--force" if !force => force = true,
            "--only" => {
                let (name, rest) = options
                    .split_first()
                    .ok_or_else(|| invalid("--only requires a path"))?;
                only.insert(*name);
                options = rest;
            }
            _ => return Err(invalid("invalid extract option")),
        }
    }
    if !only.is_empty() {
        let pak = Pak::open(path)?;
        let available: BTreeSet<_> = pak.entries().map(|e| e.path.as_str()).collect();
        let missing: Vec<_> = only
            .difference(&available)
            .map(|name| json_string(name))
            .collect();
        if !missing.is_empty() {
            return Err(Error::Invalid(format!(
                "missing entries: {}",
                missing.join(", ")
            )));
        }
    }
    Pak::extract_all_with_force(
        path,
        dir,
        |name| only.is_empty() || only.contains(name),
        force,
    )?;
    Ok(())
}

fn create(dir: &str, path: &str, mut options: &[&str]) -> Result<()> {
    let mut force = false;
    let mut chunk = None;
    while let Some((option, rest)) = options.split_first() {
        options = rest;
        match *option {
            "--force" if !force => force = true,
            "--chunk-size" if chunk.is_none() => {
                let (size, rest) = options
                    .split_first()
                    .ok_or_else(|| invalid("--chunk-size requires bytes"))?;
                chunk = Some(
                    size.parse::<u64>()
                        .map_err(|_| invalid("invalid chunk size"))?,
                );
                options = rest;
            }
            _ => return Err(invalid("invalid create option")),
        }
    }
    let root = Path::new(dir);
    let mut builder = PakBuilder::new();
    collect(&mut builder, root, root)?;
    builder.write_with_force(path, chunk, force)
}

fn run() -> Result<()> {
    let args: Vec<String> = std::env::args_os()
        .skip(1)
        .map(|s| s.into_string().map_err(|_| invalid("non-UTF-8 argument")))
        .collect::<Result<_>>()?;
    let args: Vec<&str> = args.iter().map(String::as_str).collect();
    match args.as_slice() {
        ["list", path] | ["list", path, "--json"] => {
            let pak = Pak::open(path)?;
            let mut out = io::BufWriter::new(io::stdout().lock());
            if args.len() == 3 {
                write!(out, "[")?;
                for (i, entry) in pak.entries().enumerate() {
                    if i != 0 { write!(out, ",")?; }
                    write!(out, "{{\"path\":{},\"size\":{},\"crc32\":\"{:08x}\",\"archive\":{},\"offset\":{}}}",
                        json_string(&entry.path), entry.size(), entry.crc32, entry.archive_index, entry.offset)?;
                }
                writeln!(out, "]")?;
            } else {
                for entry in pak.entries() {
                    if entry.path.chars().any(char::is_control) { return Err(invalid("control character in path")); }
                    writeln!(out, "{} {} {:08x}", entry.path, entry.size(), entry.crc32)?;
                }
            }
            out.flush()?;
        }
        ["extract", path, dir, options @ ..] => extract(path, dir, options)?,
        ["create", dir, path, options @ ..] => create(dir, path, options)?,
        _ => return Err(invalid("usage: minify-vpk list <pak> [--json] | extract <pak> <dir> [--only <path>]... [--force] | create <dir> <out.vpk> [--chunk-size <bytes>] [--force]")),
    }
    Ok(())
}

fn main() {
    if let Err(error) = run() {
        let message = error.to_string().replace(['\r', '\n'], " ");
        eprintln!("{message}");
        std::process::exit(1);
    }
}
