use minify_vpk::{Error, Pak, PakBuilder, Result};
use std::collections::{BTreeSet, HashSet};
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
    if only.is_empty() {
        Pak::extract_all_with_force(path, dir, |_| true, force)?;
        return Ok(());
    }

    // One open does both jobs: the entries it was asked for are checked against the archive,
    // and the same archive is then extracted from. Opening it twice read the whole index of
    // the game's pak twice, which was most of what a remap's unpack cost.
    let pak = Pak::open(path)?;
    // References into the archive, not a clone of every path in it: the game's pak
    // has a hundred thousand, and they were copied just to ask after a handful.
    let available: HashSet<&str> = pak.entries().map(|e| e.path.as_str()).collect();
    let missing: Vec<_> = only
        .iter()
        .filter(|name| !available.contains(name.as_str()))
        .map(|name| json_string(name))
        .collect();
    if !missing.is_empty() {
        return Err(Error::Invalid(format!(
            "missing entries: {}",
            missing.join(", ")
        )));
    }
    pak.extract_into(dir, |name| only.contains(name), force)?;
    Ok(())
}

/// Entries the archive carries without a file on disk: one `pak path<TAB>file` per line.
///
/// A patch hides tens of thousands of game files by replacing each of them with a blank
/// one, and creating that many files - on a filesystem with an antivirus watching it, then
/// reading them back here and deleting them again - is a large part of the time a patch
/// takes. The entries are built from the blank file the line names instead.
///
/// A path that is already an entry was packed from the folder: a mod staged that file
/// after another mod's rule hid it, and the file is what the game should see.
fn add_blanks(builder: &mut PakBuilder, list: &str) -> Result<()> {
    let text = fs::read_to_string(list)?;
    for (number, line) in text.lines().enumerate() {
        if line.is_empty() {
            continue;
        }
        let (entry, source) = line
            .split_once('\t')
            .ok_or_else(|| Error::Invalid(format!("blank list line {}: no file", number + 1)))?;
        if !builder.contains(entry) {
            builder.add_file(entry, source)?;
        }
    }
    Ok(())
}

fn create(dir: &str, path: &str, mut options: &[&str]) -> Result<()> {
    let mut force = false;
    let mut chunk = None;
    let mut blanks: Option<&str> = None;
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
            "--blank-list" if blanks.is_none() => {
                let (list, rest) = options
                    .split_first()
                    .ok_or_else(|| invalid("--blank-list requires a file"))?;
                blanks = Some(*list);
                options = rest;
            }
            _ => return Err(invalid("invalid create option")),
        }
    }
    let root = Path::new(dir);
    let mut builder = PakBuilder::new();
    collect(&mut builder, root, root)?;
    if let Some(list) = blanks {
        add_blanks(&mut builder, list)?;
    }
    builder.write_with_force(path, chunk, force)
}

/// Serves jobs over standard input until the caller goes away.
///
/// A job per process was most of what a small unpack cost on Windows, and a patch hands the
/// helper a dozen of them: one per archive it unpacks. Here a request is one line whose
/// arguments are joined by tabs (which cannot appear in a path) and the answer is `ok` or
/// `err<TAB>message`. The loop ends when standard input closes, which happens on its own
/// when the patch exits - even if it crashes - so no orphan is left behind.
fn serve() -> Result<()> {
    let stdin = io::stdin();
    let mut stdout = io::BufWriter::new(io::stdout().lock());
    let mut line = String::new();
    loop {
        line.clear();
        if stdin.read_line(&mut line)? == 0 {
            return Ok(());
        }
        let request = line.trim_end_matches(['\r', '\n']);
        if request.is_empty() {
            continue;
        }
        if request == "quit" {
            return Ok(());
        }
        let args: Vec<&str> = request.split('\t').collect();
        // One answer line per request, flushed before the next one is read: the caller waits
        // for it and has no other way to tell that a job is done.
        match run_args(&args) {
            Ok(()) => writeln!(stdout, "ok")?,
            Err(error) => {
                let message = error.to_string().replace(['\r', '\n', '\t'], " ");
                writeln!(stdout, "err\t{message}")?;
            }
        }
        stdout.flush()?;
    }
}

fn run() -> Result<()> {
    let args: Vec<String> = std::env::args_os()
        .skip(1)
        .map(|s| s.into_string().map_err(|_| invalid("non-UTF-8 argument")))
        .collect::<Result<_>>()?;
    let args: Vec<&str> = args.iter().map(String::as_str).collect();
    if args.len() == 1 && args[0] == "--server" {
        return serve();
    }
    run_args(&args)
}

fn run_args(args: &[&str]) -> Result<()> {
    match args {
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
        _ => return Err(invalid("usage: minify-vpk list <pak> [--json] | extract <pak> <dir> [--only <path>]... [--force] | create <dir> <out.vpk> [--chunk-size <bytes>] [--blank-list <file>] [--force] | --server")),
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
