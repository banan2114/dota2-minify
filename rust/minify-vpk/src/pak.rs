use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet};
use std::fmt;
use std::fs::{self, File, OpenOptions};
use std::io::{self, BufWriter, Read, Seek, SeekFrom, Write};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};

use crate::md5::{self, Md5};

const MAGIC: u32 = 0x55aa1234;
const DIR: u16 = 0x7fff;
const BUFFER: usize = 64 * 1024;
const HASH_BLOCK: u64 = 1024 * 1024;
static TEMP_ID: AtomicU64 = AtomicU64::new(0);

#[derive(Debug)]
pub enum Error {
    Io(io::Error),
    Invalid(String),
    NotFound(String),
}

pub type Result<T> = std::result::Result<T, Error>;

impl fmt::Display for Error {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        match self {
            Self::Io(e) => write!(f, "{e}"),
            Self::Invalid(s) => write!(f, "invalid VPK: {s}"),
            Self::NotFound(s) => write!(f, "entry not found: {s}"),
        }
    }
}

impl std::error::Error for Error {
    fn source(&self) -> Option<&(dyn std::error::Error + 'static)> {
        match self {
            Self::Io(e) => Some(e),
            _ => None,
        }
    }
}

impl From<io::Error> for Error {
    fn from(e: io::Error) -> Self {
        Self::Io(e)
    }
}

fn invalid(message: impl Into<String>) -> Error {
    Error::Invalid(message.into())
}

fn u32le(r: &mut impl Read) -> Result<u32> {
    let mut b = [0; 4];
    r.read_exact(&mut b)?;
    Ok(u32::from_le_bytes(b))
}

/// Reads the pak directory tree out of memory.
///
/// The game's archive carries a hundred thousand entries, and its tree was read a byte at
/// a time through a buffered reader: every path string cost one `read_exact` per byte,
/// which was most of what opening that archive spent its time on.
struct TreeCursor<'a> {
    bytes: &'a [u8],
    at: usize,
}

impl TreeCursor<'_> {
    fn string(&mut self) -> Result<String> {
        let found = self.bytes[self.at..].iter().position(|&byte| byte == 0);
        let end = self.at + found.ok_or_else(|| invalid("truncated tree"))?;
        if end - self.at > 4096 {
            return Err(invalid("tree string too long"));
        }
        let text = std::str::from_utf8(&self.bytes[self.at..end])
            .map_err(|_| invalid("tree string is not UTF-8"))?;
        self.at = end + 1;
        Ok(text.to_owned())
    }

    fn take(&mut self, count: usize) -> Result<&[u8]> {
        let end = self
            .at
            .checked_add(count)
            .ok_or_else(|| invalid("truncated tree"))?;
        let slice = self
            .bytes
            .get(self.at..end)
            .ok_or_else(|| invalid("truncated tree"))?;
        self.at = end;
        Ok(slice)
    }

    fn u16le(&mut self) -> Result<u16> {
        let bytes = self.take(2)?;
        Ok(u16::from_le_bytes([bytes[0], bytes[1]]))
    }

    fn u32le(&mut self) -> Result<u32> {
        let bytes = self.take(4)?;
        Ok(u32::from_le_bytes([bytes[0], bytes[1], bytes[2], bytes[3]]))
    }
}

#[derive(Debug, Clone)]
pub struct Entry {
    pub path: String,
    pub crc32: u32,
    pub preload: u16,
    pub archive_index: u16,
    pub offset: u32,
    /// Length of the data after the preload bytes.
    pub length: u32,
    preload_data: Vec<u8>,
}

impl Entry {
    pub fn size(&self) -> u64 {
        u64::from(self.preload) + u64::from(self.length)
    }
}

#[derive(Debug)]
pub struct Pak {
    path: PathBuf,
    version: u32,
    data_start: u64,
    entries: Vec<Entry>,
}

fn chunk_path(path: &Path, index: u16) -> Result<PathBuf> {
    let stem = path
        .file_stem()
        .and_then(|s| s.to_str())
        .ok_or_else(|| invalid("invalid archive filename"))?;
    let stem = stem.strip_suffix("_dir").unwrap_or(stem);
    Ok(path.with_file_name(format!("{stem}_{index:03}.vpk")))
}

impl Pak {
    pub fn open(path: impl AsRef<Path>) -> Result<Self> {
        let path = path.as_ref().to_path_buf();
        let mut file = File::open(&path)?;
        let file_len = file.metadata()?.len();
        if u32le(&mut file)? != MAGIC {
            return Err(invalid("bad magic"));
        }
        let version = u32le(&mut file)?;
        let tree_size = u64::from(u32le(&mut file)?);
        let (header_size, data_size) = match version {
            1 => (12_u64, None),
            2 => {
                let data = u64::from(u32le(&mut file)?);
                let archive_md5 = u64::from(u32le(&mut file)?);
                let other_md5 = u64::from(u32le(&mut file)?);
                let signature = u64::from(u32le(&mut file)?);
                if 28 + tree_size + data + archive_md5 + other_md5 + signature > file_len {
                    return Err(invalid("truncated sections"));
                }
                (28, Some(data))
            }
            _ => return Err(invalid("unsupported version")),
        };
        let data_start = header_size + tree_size;
        if data_start > file_len {
            return Err(invalid("truncated tree"));
        }
        let data_size = data_size.unwrap_or(file_len - data_start);
        let mut buffer = vec![0; tree_size as usize];
        file.read_exact(&mut buffer)?;
        let mut tree = TreeCursor {
            bytes: &buffer,
            at: 0,
        };
        let mut entries = Vec::new();
        loop {
            let ext = tree.string()?;
            if ext.is_empty() {
                break;
            }
            loop {
                let dir = tree.string()?;
                if dir.is_empty() {
                    break;
                }
                loop {
                    let name = tree.string()?;
                    if name.is_empty() {
                        break;
                    }
                    let crc32 = tree.u32le()?;
                    let preload = tree.u16le()?;
                    let archive_index = tree.u16le()?;
                    let offset = tree.u32le()?;
                    let length = tree.u32le()?;
                    if tree.u16le()? != 0xffff {
                        return Err(invalid("bad entry terminator"));
                    }
                    let preload_data = tree.take(usize::from(preload))?.to_vec();
                    let filename = if ext == " " {
                        name
                    } else {
                        format!("{name}.{ext}")
                    };
                    let path = if dir == " " {
                        filename
                    } else {
                        format!("{dir}/{filename}")
                    };
                    if archive_index == DIR && u64::from(offset) + u64::from(length) > data_size {
                        return Err(invalid("entry exceeds data section"));
                    }
                    entries.push(Entry {
                        path,
                        crc32,
                        preload,
                        archive_index,
                        offset,
                        length,
                        preload_data,
                    });
                }
            }
        }
        if tree.at != buffer.len() {
            return Err(invalid("unexpected bytes after tree"));
        }
        // Duplicates are hunted in a sorted copy of the references afterwards, rather than
        // cloning every path into a set while parsing.
        let mut paths: Vec<&str> = entries.iter().map(|entry| entry.path.as_str()).collect();
        paths.sort_unstable();
        if paths.windows(2).any(|pair| pair[0] == pair[1]) {
            return Err(invalid("duplicate entry"));
        }
        Ok(Self {
            path,
            version,
            data_start,
            entries,
        })
    }

    pub fn version(&self) -> u32 {
        self.version
    }
    pub fn data_start(&self) -> u64 {
        self.data_start
    }
    pub fn entries(&self) -> impl Iterator<Item = &Entry> {
        self.entries.iter()
    }

    /// Verify the three v2 self hashes. Does not verify per-chunk hashes or signatures.
    pub fn verify_self_hashes(&self) -> Result<()> {
        let mut file = File::open(&self.path)?;
        if u32le(&mut file)? != MAGIC || u32le(&mut file)? != 2 {
            return Err(invalid("self hashes require a v2 archive"));
        }
        let tree_size = u64::from(u32le(&mut file)?);
        let data_size = u64::from(u32le(&mut file)?);
        let chunk_size = u64::from(u32le(&mut file)?);
        if u32le(&mut file)? != 48 {
            return Err(invalid("self hash section must be 48 bytes"));
        }
        let signature_size = u64::from(u32le(&mut file)?);
        let self_start = 28 + tree_size + data_size + chunk_size;
        if self_start + 48 + signature_size > file.metadata()?.len() {
            return Err(invalid("truncated sections"));
        }
        let tree_hash = hash_range(&mut file, 28, tree_size)?;
        let chunk_hash = hash_range(&mut file, 28 + tree_size + data_size, chunk_size)?;
        let whole_hash = hash_range(&mut file, 0, self_start + 32)?;
        file.seek(SeekFrom::Start(self_start))?;
        let mut stored = [0; 48];
        file.read_exact(&mut stored)?;
        if stored[..16] != tree_hash || stored[16..32] != chunk_hash || stored[32..] != whole_hash {
            return Err(invalid("self hash mismatch"));
        }
        Ok(())
    }

    pub fn read_entry(&self, path: &str, writer: &mut impl Write) -> Result<()> {
        let entry = self
            .entries
            .iter()
            .find(|e| e.path == path)
            .ok_or_else(|| Error::NotFound(path.to_owned()))?;
        self.copy_entry(entry, writer)
    }

    fn copy_entry(&self, entry: &Entry, writer: &mut impl Write) -> Result<()> {
        self.copy_entry_cached(entry, writer, &mut None)
    }

    fn copy_entry_cached(
        &self,
        entry: &Entry,
        writer: &mut impl Write,
        handle: &mut Option<(PathBuf, File, u64)>,
    ) -> Result<()> {
        let mut crc = Crc::new();
        writer.write_all(&entry.preload_data)?;
        crc.update(&entry.preload_data);
        if entry.length != 0 {
            let (path, start) = if entry.archive_index == DIR {
                (self.path.clone(), self.data_start + u64::from(entry.offset))
            } else {
                (
                    chunk_path(&self.path, entry.archive_index)?,
                    u64::from(entry.offset),
                )
            };
            // Extracting a set opens the chunk an entry lives in again and again: entries
            // run together by folder, so they usually share one. The last handle is kept
            // and only its position moves.
            let reuse = handle
                .as_ref()
                .is_some_and(|(cached, _, _)| cached == &path);
            if !reuse {
                let file = File::open(&path)?;
                let len = file.metadata()?.len();
                *handle = Some((path, file, len));
            }
            let Some((_, file, len)) = handle.as_mut() else {
                return Err(invalid("missing chunk handle"));
            };
            if start + u64::from(entry.length) > *len {
                return Err(invalid("entry exceeds archive file"));
            }
            file.seek(SeekFrom::Start(start))?;
            copy_crc(file, writer, u64::from(entry.length), &mut crc)?;
        }
        if crc.finish() != entry.crc32 {
            return Err(invalid("entry CRC mismatch"));
        }
        Ok(())
    }

    /// Extract selected entries, skipping existing regular files.
    pub fn extract_all(
        path: impl AsRef<Path>,
        target: impl AsRef<Path>,
        filter: impl Fn(&str) -> bool,
    ) -> Result<usize> {
        Self::extract_all_with_force(path, target, filter, false)
    }

    /// When force is true, replace existing regular files after validating the new contents.
    pub fn extract_all_with_force(
        path: impl AsRef<Path>,
        target: impl AsRef<Path>,
        filter: impl Fn(&str) -> bool,
        force: bool,
    ) -> Result<usize> {
        Self::open(path)?.extract_into(target, filter, force)
    }

    /// Extracts entries of an archive that is already open.
    ///
    /// Opening a pak reads its whole index, which for the game's archive is a hundred
    /// thousand entries; a caller that already holds one - the helper does, to check that
    /// the entries it was asked for exist - extracts through this instead of opening the
    /// same file a second time.
    pub fn extract_into(
        &self,
        target: impl AsRef<Path>,
        filter: impl Fn(&str) -> bool,
        force: bool,
    ) -> Result<usize> {
        // Validate the entire tree before creating anything.
        for entry in &self.entries {
            validate_path(&entry.path)?;
        }
        fs::create_dir_all(target.as_ref())?;
        let root = fs::canonicalize(target.as_ref())?;
        let mut count = 0;
        // Every folder an extraction creates is checked the way the loop below always
        // checked it - created, not a symlink, still inside the target - but only once,
        // however many entries live in it. Resolving the same folders for every file in a
        // dump was a visible part of unpacking the game's archive.
        let mut checked: HashSet<PathBuf> = HashSet::new();
        let mut handle: Option<(PathBuf, File, u64)> = None;
        for entry in self.entries.iter().filter(|e| filter(&e.path)) {
            let mut parts = entry.path.split('/').peekable();
            let mut dest = root.clone();
            while let Some(part) = parts.next() {
                dest.push(part);
                if parts.peek().is_some() && !checked.contains(&dest) {
                    match fs::create_dir(&dest) {
                        Ok(()) => (),
                        Err(e) if e.kind() == io::ErrorKind::AlreadyExists => (),
                        Err(e) => return Err(e.into()),
                    }
                    let meta = fs::symlink_metadata(&dest)?;
                    if meta.file_type().is_symlink() || !meta.is_dir() {
                        return Err(invalid("unsafe extraction directory"));
                    }
                    if !fs::canonicalize(&dest)?.starts_with(&root) {
                        return Err(invalid("extraction escaped target"));
                    }
                    checked.insert(dest.clone());
                }
            }
            let exists = match fs::symlink_metadata(&dest) {
                Ok(meta) if meta.file_type().is_symlink() || !meta.is_file() => {
                    return Err(invalid("unsafe extraction destination"));
                }
                Ok(_) => true,
                Err(e) if e.kind() == io::ErrorKind::NotFound => false,
                Err(e) => return Err(e.into()),
            };
            if exists && !force {
                continue;
            }
            // Rename a verified temporary file over the destination. This also avoids
            // modifying other paths that may be hard links to the existing file.
            let (output, mut file) = if exists {
                temporary_file(
                    &root,
                    dest.parent()
                        .ok_or_else(|| invalid("invalid destination"))?,
                )?
            } else {
                let file = OpenOptions::new()
                    .write(true)
                    .create_new(true)
                    .open(&dest)?;
                (dest.clone(), file)
            };
            let result = self
                .copy_entry_cached(entry, &mut file, &mut handle)
                .and_then(|()| {
                    file.flush()?;
                    Ok(())
                });
            drop(file);
            if let Err(e) = result {
                let _ = fs::remove_file(&output);
                return Err(e);
            }
            if exists {
                if let Err(e) = fs::rename(&output, &dest) {
                    let _ = fs::remove_file(&output);
                    return Err(e.into());
                }
            }
            count += 1;
        }
        Ok(count)
    }
}

fn temporary_file(root: &Path, parent: &Path) -> Result<(PathBuf, File)> {
    if !parent.starts_with(root) {
        return Err(invalid("unsafe extraction directory"));
    }
    loop {
        let id = TEMP_ID.fetch_add(1, Ordering::Relaxed);
        let path = parent.join(format!(".minify-vpk-{}-{id}.tmp", std::process::id()));
        match OpenOptions::new().write(true).create_new(true).open(&path) {
            Ok(file) => return Ok((path, file)),
            Err(e) if e.kind() == io::ErrorKind::AlreadyExists => continue,
            Err(e) => return Err(e.into()),
        }
    }
}

fn hash_range(file: &mut File, start: u64, mut size: u64) -> Result<[u8; 16]> {
    file.seek(SeekFrom::Start(start))?;
    let mut hash = Md5::new();
    let mut buf = [0; BUFFER];
    while size > 0 {
        let n = size.min(BUFFER as u64) as usize;
        file.read_exact(&mut buf[..n])?;
        hash.update(&buf[..n]);
        size -= n as u64;
    }
    Ok(hash.finish())
}

struct HashWriter<W> {
    inner: W,
    hash: Md5,
}

impl<W: Write> Write for HashWriter<W> {
    fn write(&mut self, data: &[u8]) -> io::Result<usize> {
        let n = self.inner.write(data)?;
        self.hash.update(&data[..n]);
        Ok(n)
    }

    fn flush(&mut self) -> io::Result<()> {
        self.inner.flush()
    }
}

#[derive(Default)]
struct BlockHashes {
    archive: Option<u16>,
    offset: u64,
    used: u32,
    hash: Md5,
    records: Vec<u8>,
}

impl BlockHashes {
    fn start(&mut self, archive: u16) {
        // Anything embedded in the directory file stays out of the table, which is what
        // the Python packer this replaces writes and what the game already consumes.
        let target = (archive != DIR).then_some(archive);
        if self.archive != target {
            self.finish_block();
            self.archive = target;
            self.offset = 0;
            self.used = 0;
            self.hash = Md5::new();
        }
    }

    fn update(&mut self, mut data: &[u8]) {
        // Embedded data is not hashed at all, so `used` stays put instead of filling up.
        if self.archive.is_none() {
            return;
        }
        while !data.is_empty() {
            let n = data.len().min(HASH_BLOCK as usize - self.used as usize);
            self.hash.update(&data[..n]);
            self.used += n as u32;
            data = &data[n..];
            if u64::from(self.used) == HASH_BLOCK {
                self.finish_block();
            }
        }
    }

    fn finish_block(&mut self) {
        if let Some(archive) = self.archive {
            if self.used != 0 {
                self.records.extend_from_slice(&archive.to_le_bytes());
                self.records.extend_from_slice(&0u16.to_le_bytes());
                self.records
                    .extend_from_slice(&(self.offset as u32).to_le_bytes());
                self.records.extend_from_slice(&self.used.to_le_bytes());
                self.records
                    .extend_from_slice(&std::mem::take(&mut self.hash).finish());
                self.offset += u64::from(self.used);
                self.used = 0;
            }
        }
    }
}

struct BlockWriter<'a> {
    writer: &'a mut dyn Write,
    hashes: &'a mut BlockHashes,
}

impl Write for BlockWriter<'_> {
    fn write(&mut self, data: &[u8]) -> io::Result<usize> {
        let n = self.writer.write(data)?;
        self.hashes.update(&data[..n]);
        Ok(n)
    }

    fn flush(&mut self) -> io::Result<()> {
        self.writer.flush()
    }
}

fn validate_path(path: &str) -> Result<()> {
    if path.is_empty() || path.contains("..") || path.contains(['\\', ':', '\0']) {
        return Err(invalid("unsafe entry path"));
    }
    for part in path.split('/') {
        let stem = part.split('.').next().unwrap_or("").to_ascii_uppercase();
        let device = matches!(stem.as_str(), "CON" | "PRN" | "AUX" | "NUL")
            || (stem.len() == 4
                && (stem.starts_with("COM") || stem.starts_with("LPT"))
                && matches!(stem.as_bytes()[3], b'1'..=b'9'));
        if part.is_empty()
            || part == "."
            || part.ends_with([' ', '.'])
            || device
            || part.chars().any(|c| c < ' ' || "<>\"|?*".contains(c))
        {
            return Err(invalid("unsafe entry path"));
        }
    }
    Ok(())
}

struct Crc(u32);
const CRC_TABLES: [[u32; 256]; 8] = crc_tables();

const fn crc_tables() -> [[u32; 256]; 8] {
    let mut tables = [[0; 256]; 8];
    let mut i = 0;
    while i < 256 {
        let mut value = i as u32;
        let mut bit = 0;
        while bit < 8 {
            value = (value >> 1) ^ (0xedb88320 & 0u32.wrapping_sub(value & 1));
            bit += 1;
        }
        tables[0][i] = value;
        i += 1;
    }
    // Derived only once the first table is whole: each row reads entries of it by value,
    // and a half-filled table would silently derive the rest from zeroes.
    let mut n = 1;
    while n < 8 {
        let mut i = 0;
        while i < 256 {
            let previous = tables[n - 1][i];
            tables[n][i] = (previous >> 8) ^ tables[0][(previous & 0xff) as usize];
            i += 1;
        }
        n += 1;
    }
    tables
}

impl Crc {
    fn new() -> Self {
        Self(!0)
    }
    fn update(&mut self, mut data: &[u8]) {
        // Slicing by eight: eight bytes at a time through eight tables. A build is
        // hundreds of megabytes and its checksum is computed over every byte of it
        // twice - once ahead across the cores, once as the data is written - so the
        // one-byte table loop was a visible part of packing a patch.
        while data.len() >= 8 {
            let low = u32::from_le_bytes([data[0], data[1], data[2], data[3]]) ^ self.0;
            let high = u32::from_le_bytes([data[4], data[5], data[6], data[7]]);
            self.0 = CRC_TABLES[7][(low & 0xff) as usize]
                ^ CRC_TABLES[6][((low >> 8) & 0xff) as usize]
                ^ CRC_TABLES[5][((low >> 16) & 0xff) as usize]
                ^ CRC_TABLES[4][(low >> 24) as usize]
                ^ CRC_TABLES[3][(high & 0xff) as usize]
                ^ CRC_TABLES[2][((high >> 8) & 0xff) as usize]
                ^ CRC_TABLES[1][((high >> 16) & 0xff) as usize]
                ^ CRC_TABLES[0][(high >> 24) as usize];
            data = &data[8..];
        }
        for &byte in data {
            self.0 = (self.0 >> 8) ^ CRC_TABLES[0][((self.0 ^ u32::from(byte)) & 0xff) as usize];
        }
    }
    fn finish(self) -> u32 {
        !self.0
    }
}

/// The checksum and size of every file, read once across the cores a machine has.
///
/// The pass over the files only reads them: the work in it is the checksum, and the CRC
/// over a whole build is slow enough on one core to be worth spreading out.
fn checksums(files: &BTreeMap<String, Source>) -> Result<Vec<(u32, u64)>> {
    let sources: Vec<&Source> = files.values().collect();
    let mut sums = vec![(0_u32, 0_u64); sources.len()];
    let workers = std::thread::available_parallelism()
        .map(|count| count.get())
        .unwrap_or(1)
        .clamp(1, 8)
        .min(sources.len());
    if workers < 2 {
        for (source, slot) in sources.iter().zip(sums.iter_mut()) {
            *slot = checksum(source)?;
        }
        return Ok(sums);
    }
    let chunk = sources.len().div_ceil(workers);
    std::thread::scope(|scope| -> Result<()> {
        let mut handles = Vec::new();
        for (sources, sums) in sources.chunks(chunk).zip(sums.chunks_mut(chunk)) {
            handles.push(scope.spawn(move || -> Result<()> {
                for (source, slot) in sources.iter().zip(sums.iter_mut()) {
                    *slot = checksum(source)?;
                }
                Ok(())
            }));
        }
        for handle in handles {
            handle
                .join()
                .map_err(|_| invalid("a checksum worker panicked"))??;
        }
        Ok(())
    })?;
    Ok(sums)
}

fn checksum(source: &Source) -> Result<(u32, u64)> {
    let mut reader = source.reader()?;
    let mut crc = Crc::new();
    let mut size = 0_u64;
    let mut buf = [0; BUFFER];
    loop {
        let n = reader.read(&mut buf)?;
        if n == 0 {
            break;
        }
        size = size
            .checked_add(n as u64)
            .ok_or_else(|| invalid("file too large"))?;
        crc.update(&buf[..n]);
    }
    Ok((crc.finish(), size))
}

fn copy_crc(
    reader: &mut impl Read,
    writer: &mut impl Write,
    mut size: u64,
    crc: &mut Crc,
) -> Result<()> {
    let mut buf = [0; BUFFER];
    while size > 0 {
        let n = size.min(BUFFER as u64) as usize;
        reader.read_exact(&mut buf[..n])?;
        writer.write_all(&buf[..n])?;
        crc.update(&buf[..n]);
        size -= n as u64;
    }
    Ok(())
}

enum Source {
    File(PathBuf),
    Bytes(Vec<u8>),
}

impl Source {
    fn reader(&self) -> Result<Box<dyn Read + '_>> {
        match self {
            Self::File(path) => Ok(Box::new(File::open(path)?)),
            Self::Bytes(data) => Ok(Box::new(data.as_slice())),
        }
    }
}

#[derive(Default)]
pub struct PakBuilder {
    files: BTreeMap<String, Source>,
}

impl PakBuilder {
    pub fn new() -> Self {
        Self::default()
    }

    pub fn add_file(&mut self, path: &str, source: impl AsRef<Path>) -> Result<()> {
        self.add(path, Source::File(source.as_ref().to_path_buf()))
    }

    pub fn add_bytes(&mut self, path: &str, data: &[u8]) -> Result<()> {
        self.add(path, Source::Bytes(data.to_vec()))
    }

    /// Whether an entry for `path` is already there.
    pub fn contains(&self, path: &str) -> bool {
        self.files.contains_key(path)
    }

    fn add(&mut self, path: &str, source: Source) -> Result<()> {
        validate_path(path)?;
        if self.files.contains_key(path) {
            return Err(invalid("duplicate entry"));
        }
        self.files.insert(path.to_owned(), source);
        Ok(())
    }

    /// With force, build in a sibling directory before replacing the output family.
    pub fn write_with_force(
        &self,
        path: impl AsRef<Path>,
        chunk_size: Option<u64>,
        force: bool,
    ) -> Result<()> {
        let path = path.as_ref();
        if !force {
            return self.write(path, chunk_size);
        }
        let filename = path
            .file_name()
            .ok_or_else(|| invalid("invalid output filename"))?;
        let stem = path
            .file_stem()
            .and_then(|s| s.to_str())
            .ok_or_else(|| invalid("invalid output filename"))?;
        let prefix = format!("{}_", stem.strip_suffix("_dir").unwrap_or(stem));
        let parent = path
            .parent()
            .filter(|p| !p.as_os_str().is_empty())
            .unwrap_or(Path::new("."));
        let mut old_chunks = Vec::new();
        for item in fs::read_dir(parent)? {
            let item = item?;
            let name = item.file_name();
            let Some(name) = name.to_str() else { continue };
            let Some(number) = name
                .strip_prefix(&prefix)
                .and_then(|s| s.strip_suffix(".vpk"))
            else {
                continue;
            };
            let Ok(index) = number.parse::<u16>() else {
                continue;
            };
            if index < DIR && number == format!("{index:03}") {
                require_regular_or_missing(&item.path())?;
                old_chunks.push(item.path());
            }
        }
        require_regular_or_missing(path)?;
        let stage = loop {
            let id = TEMP_ID.fetch_add(1, Ordering::Relaxed);
            let candidate = parent.join(format!(".minify-vpk-stage-{}-{id}", std::process::id()));
            match fs::create_dir(&candidate) {
                Ok(()) => break candidate,
                Err(e) if e.kind() == io::ErrorKind::AlreadyExists => continue,
                Err(e) => return Err(e.into()),
            }
        };
        let result = (|| -> Result<()> {
            let staged_dir = stage.join(filename);
            self.write(&staged_dir, chunk_size)?;
            let mut chunks = Vec::new();
            for item in fs::read_dir(&stage)? {
                let item = item?;
                if item.file_name() != filename {
                    chunks.push((item.path(), parent.join(item.file_name())));
                }
            }
            for (_, dest) in &chunks {
                require_regular_or_missing(dest)?;
            }
            let new_chunks: BTreeSet<_> = chunks.iter().map(|(_, dest)| dest.clone()).collect();
            // Publish the directory file last, once all new chunks are in place.
            for (source, dest) in chunks {
                fs::rename(source, dest)?;
            }
            fs::rename(staged_dir, path)?;
            for old in old_chunks {
                if !new_chunks.contains(&old) {
                    fs::remove_file(old)?;
                }
            }
            Ok(())
        })();
        let _ = fs::remove_dir_all(&stage);
        result
    }

    /// Write a v2 archive. Output files must not already exist.
    pub fn write(&self, path: impl AsRef<Path>, chunk_size: Option<u64>) -> Result<()> {
        let path = path.as_ref();
        if chunk_size == Some(0) {
            return Err(invalid("zero chunk size"));
        }
        // A chunked archive is written in a single pass over the sources. Its directory
        // file carries no file data - the bytes live in the chunk files - so the tree can
        // be left as a placeholder while the data streams out, and patched in place
        // afterwards with the checksums the streaming computed. The tree's size and
        // layout depend only on the names and sizes, which a metadata read gives without
        // touching the contents. That saves the separate checksum pass, which read every
        // source once before the write read it again.
        //
        // An unchunked archive embeds its data in the directory file after the tree, and
        // the whole-file hash covers all of it in file order: the tree cannot be patched
        // in afterwards without hashing the data a second time. Those keep the checksum
        // pass ahead of the write, as before.
        let chunked = chunk_size.is_some();
        let (sizes, known_crcs): (Vec<u64>, Option<Vec<u32>>) = if chunked {
            let sizes = self
                .files
                .values()
                .map(source_size)
                .collect::<Result<Vec<_>>>()?;
            (sizes, None)
        } else {
            let sums = checksums(&self.files)?;
            let crcs = sums.iter().map(|(crc, _)| *crc).collect();
            let sizes = sums.iter().map(|(_, size)| *size).collect();
            (sizes, Some(crcs))
        };
        let (records, hash_size, data_total) = plan(&self.files, &sizes, chunk_size)?;
        let (mut tree, crc_at) = tree_template(&records)?;
        let tree_size = u32::try_from(tree.len()).map_err(|_| invalid("tree too large"))?;
        let data_size = if chunked { 0 } else { data_total as u32 };
        let mut created = Vec::new();
        let result = (|| -> Result<()> {
            let file = OpenOptions::new().write(true).create_new(true).open(path)?;
            created.push(path.to_path_buf());
            let mut header = Vec::new();
            for n in [MAGIC, 2, tree_size, data_size, hash_size, 48, 0] {
                header.extend_from_slice(&n.to_le_bytes());
            }
            if chunked {
                let mut dir = BufWriter::new(file);
                dir.write_all(&header)?;
                dir.write_all(&vec![0; tree.len()])?;
                let mut chunk: Option<(u16, BufWriter<File>)> = None;
                let mut hashes = BlockHashes::default();
                let mut crcs = Vec::with_capacity(records.len());
                for record in &records {
                    hashes.start(record.archive);
                    if chunk.as_ref().map(|(i, _)| *i) != Some(record.archive) {
                        if let Some((_, mut old)) = chunk.take() {
                            old.flush()?;
                        }
                        let name = chunk_path(path, record.archive)?;
                        let file = OpenOptions::new()
                            .write(true)
                            .create_new(true)
                            .open(&name)?;
                        created.push(name);
                        chunk = Some((record.archive, BufWriter::new(file)));
                    }
                    let writer = &mut chunk.as_mut().ok_or_else(|| invalid("missing chunk"))?.1;
                    let mut reader = record.source.reader()?;
                    let mut crc = Crc::new();
                    let mut blocks = BlockWriter {
                        writer,
                        hashes: &mut hashes,
                    };
                    copy_crc(&mut reader, &mut blocks, u64::from(record.size), &mut crc)?;
                    let mut extra = [0];
                    if reader.read(&mut extra)? != 0 {
                        return Err(invalid("source changed during build"));
                    }
                    crcs.push(crc.finish());
                }
                if let Some((_, mut file)) = chunk {
                    file.flush()?;
                }
                hashes.finish_block();
                if hashes.records.len() != hash_size as usize {
                    return Err(invalid("chunk hash size mismatch"));
                }
                patch_tree_crcs(&mut tree, &crc_at, &records, &crcs);
                // The placeholder becomes the real tree; the hash records and the self
                // hashes follow it, exactly where they are written below. Nothing else
                // is in this file: a chunked archive's data is in the chunk files.
                dir.seek(SeekFrom::Start(28))?;
                dir.write_all(&tree)?;
                dir.seek(SeekFrom::End(0))?;
                dir.write_all(&hashes.records)?;
                let tree_hash = md5::digest(&tree);
                let chunk_hash = md5::digest(&hashes.records);
                dir.write_all(&tree_hash)?;
                dir.write_all(&chunk_hash)?;
                // The whole-file hash covers header, tree, hash records and the two self
                // hashes - all of it in memory here, because the file data is elsewhere.
                let mut whole = Md5::new();
                whole.update(&header);
                whole.update(&tree);
                whole.update(&hashes.records);
                whole.update(&tree_hash);
                whole.update(&chunk_hash);
                dir.write_all(&whole.finish())?;
                dir.flush()?;
                return Ok(());
            }
            let crcs = known_crcs.ok_or_else(|| invalid("missing checksums"))?;
            patch_tree_crcs(&mut tree, &crc_at, &records, &crcs);
            let mut dir = HashWriter {
                inner: BufWriter::new(file),
                hash: Md5::new(),
            };
            dir.write_all(&header)?;
            dir.write_all(&tree)?;
            let mut hashes = BlockHashes::default();
            for (record, expected) in records.iter().zip(crcs.iter()) {
                hashes.start(record.archive);
                let writer: &mut dyn Write = &mut dir;
                let mut reader = record.source.reader()?;
                let mut crc = Crc::new();
                let mut blocks = BlockWriter {
                    writer,
                    hashes: &mut hashes,
                };
                copy_crc(&mut reader, &mut blocks, u64::from(record.size), &mut crc)?;
                let mut extra = [0];
                if reader.read(&mut extra)? != 0 || crc.finish() != *expected {
                    return Err(invalid("source changed during build"));
                }
            }
            hashes.finish_block();
            if hashes.records.len() != hash_size as usize {
                return Err(invalid("chunk hash size mismatch"));
            }
            dir.write_all(&hashes.records)?;
            dir.write_all(&md5::digest(&tree))?;
            dir.write_all(&md5::digest(&hashes.records))?;
            let whole_hash = dir.hash.clone().finish();
            dir.write_all(&whole_hash)?;
            dir.flush()?;
            Ok(())
        })();
        if result.is_err() {
            for name in created {
                let _ = fs::remove_file(name);
            }
        }
        result
    }

}

/// One entry as it will lie in the archive: where its bytes go, and how large they are.
struct Planned<'a> {
    name: &'a str,
    source: &'a Source,
    archive: u16,
    offset: u32,
    size: u32,
}

/// Lays the entries out into chunks by their sizes, and sizes the chunk hash section.
///
/// The layout is the same one the writer has always used: entries in name order, a new
/// chunk when the next file would pass the limit - unless the chunk is empty, in which
/// case an oversized file gets a chunk of its own rather than no chunk at all.
fn plan<'a>(
    files: &'a BTreeMap<String, Source>,
    sizes: &[u64],
    chunk_size: Option<u64>,
) -> Result<(Vec<Planned<'a>>, u32, u64)> {
    let mut records = Vec::with_capacity(files.len());
    let mut index = 0_u16;
    let mut offset = 0_u64;
    for ((name, source), &size) in files.iter().zip(sizes) {
        if size > u64::from(u32::MAX) {
            return Err(invalid("file too large"));
        }
        let limit = chunk_size
            .unwrap_or(u64::from(u32::MAX))
            .min(u64::from(u32::MAX));
        if offset != 0 && offset + size > limit {
            if chunk_size.is_none() {
                return Err(invalid("data section too large"));
            }
            index = index
                .checked_add(1)
                .filter(|i| *i < DIR)
                .ok_or_else(|| invalid("too many chunks"))?;
            offset = 0;
        }
        let archive = if chunk_size.is_some() { index } else { DIR };
        records.push(Planned {
            name,
            source,
            archive,
            offset: offset as u32,
            size: size as u32,
        });
        offset += size;
    }
    let mut archive_sizes = BTreeMap::<u16, u64>::new();
    for record in &records {
        if record.archive == DIR {
            continue;
        }
        let end = u64::from(record.offset) + u64::from(record.size);
        let total = archive_sizes.entry(record.archive).or_default();
        *total = (*total).max(end);
    }
    let block_count: u64 = archive_sizes
        .values()
        .map(|size| size.div_ceil(HASH_BLOCK))
        .sum();
    let hash_size =
        u32::try_from(block_count * 28).map_err(|_| invalid("chunk hash section too large"))?;
    Ok((records, hash_size, offset))
}

/// The archive tree with its checksum fields still blank, and where each one lies.
///
/// Building it from the layout alone is what lets a chunked archive reserve the tree's
/// space before any file has been read: the tree's size depends on the names only.
fn tree_template(records: &[Planned]) -> Result<(Vec<u8>, HashMap<String, usize>)> {
    type Record = (String, u16, u32, u32);
    let mut groups: BTreeMap<&str, BTreeMap<&str, BTreeMap<&str, Record>>> = BTreeMap::new();
    for record in records {
        let (dir, filename) = record.name.rsplit_once('/').unwrap_or((" ", record.name));
        let (stem, ext) = filename
            .rsplit_once('.')
            .filter(|(s, e)| !s.is_empty() && !e.is_empty())
            .unwrap_or((filename, " "));
        groups
            .entry(ext)
            .or_default()
            .entry(dir)
            .or_default()
            .insert(
                stem,
                (
                    record.name.to_owned(),
                    record.archive,
                    record.offset,
                    record.size,
                ),
            );
    }
    let mut tree = Vec::new();
    let mut crc_at = HashMap::new();
    for (ext, dirs) in groups {
        put_string(&mut tree, ext);
        for (dir, files) in dirs {
            put_string(&mut tree, dir);
            for (name, (full, archive, offset, size)) in files {
                put_string(&mut tree, name);
                crc_at.insert(full, tree.len());
                tree.extend_from_slice(&0_u32.to_le_bytes());
                tree.extend_from_slice(&0_u16.to_le_bytes());
                tree.extend_from_slice(&archive.to_le_bytes());
                tree.extend_from_slice(&offset.to_le_bytes());
                tree.extend_from_slice(&size.to_le_bytes());
                tree.extend_from_slice(&0xffff_u16.to_le_bytes());
            }
            tree.push(0);
        }
        tree.push(0);
    }
    tree.push(0);
    Ok((tree, crc_at))
}

/// Fills the checksum field of every tree entry from `crcs`, in layout order.
fn patch_tree_crcs(
    tree: &mut [u8],
    crc_at: &HashMap<String, usize>,
    records: &[Planned],
    crcs: &[u32],
) {
    for (record, crc) in records.iter().zip(crcs) {
        if let Some(&at) = crc_at.get(record.name) {
            tree[at..at + 4].copy_from_slice(&crc.to_le_bytes());
        }
    }
}

fn source_size(source: &Source) -> Result<u64> {
    match source {
        Source::File(path) => Ok(fs::metadata(path)?.len()),
        Source::Bytes(data) => Ok(data.len() as u64),
    }
}

fn require_regular_or_missing(path: &Path) -> Result<()> {
    match fs::symlink_metadata(path) {
        Ok(meta) if meta.file_type().is_symlink() || !meta.is_file() => {
            Err(invalid("output is not a regular file"))
        }
        Ok(_) => Ok(()),
        Err(e) if e.kind() == io::ErrorKind::NotFound => Ok(()),
        Err(e) => Err(e.into()),
    }
}

fn put_string(out: &mut Vec<u8>, value: &str) {
    out.extend_from_slice(value.as_bytes());
    out.push(0);
}
