//! Streaming reader and writer for Valve Pak archives.
pub mod md5;
mod pak;

pub use pak::{Entry, Error, Pak, PakBuilder, Result};
