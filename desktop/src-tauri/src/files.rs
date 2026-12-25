//! Names and places for downloaded files.

use std::io;
use std::os::unix::fs::{DirBuilderExt, PermissionsExt};
use std::path::{Path, PathBuf};
use std::{fs, fs::DirBuilder};

use tempfile::NamedTempFile;

use crate::failure::{Failure, Outcome};

/// The only kinds handed to another app. None of them runs by being opened.
const OPENABLE: [&str; 5] = ["eml", "pdf", "doc", "docx", "csv"];
const LONGEST_NAME: usize = 120;

/// A plain file name: no folders, no hidden files, no characters that disguise the ending.
pub fn clean_name(name: &str) -> String {
    let last = name.rsplit(['/', '\\']).next().unwrap_or_default();
    let kept: String = last.chars().filter(|c| !is_unwanted(*c)).collect();
    let kept = kept.trim_matches(|c: char| c == '.' || c.is_whitespace());
    if kept.is_empty() {
        return "file".to_owned();
    }
    let (stem, ending) = match kept.rsplit_once('.') {
        Some((stem, ending)) if !stem.is_empty() && ending.len() <= 10 => {
            (stem, format!(".{ending}"))
        }
        _ => (kept, String::new()),
    };
    let mut short = String::new();
    for c in stem.chars() {
        if short.len() + c.len_utf8() + ending.len() > LONGEST_NAME {
            break;
        }
        short.push(c);
    }
    format!("{}{ending}", short.trim_end())
}

fn is_unwanted(c: char) -> bool {
    c.is_control()
        || matches!(c, '<' | '>' | ':' | '"' | '|' | '?' | '*')
        // Invisible marks that change the reading direction can make "exe.pdf" out of "fdp.exe".
        || matches!(c, '\u{200b}'..='\u{200f}' | '\u{202a}'..='\u{202e}' | '\u{2060}'..='\u{2069}' | '\u{feff}')
}

/// The cleaned name, if it is a kind the app opens.
pub fn openable_name(name: &str) -> Outcome<String> {
    let name = clean_name(name);
    let ending = Path::new(&name)
        .extension()
        .and_then(|ending| ending.to_str())
        .map(str::to_ascii_lowercase);
    match ending {
        Some(ending) if OPENABLE.contains(&ending.as_str()) => Ok(name),
        _ => Err(Failure::local(
            "The app opens only email drafts, PDF, Word and CSV files. Save this one instead.",
        )),
    }
}

/// Creates a folder only this user can enter.
pub fn private_dir(path: &Path) -> io::Result<()> {
    DirBuilder::new().recursive(true).mode(0o700).create(path)?;
    fs::set_permissions(path, fs::Permissions::from_mode(0o700))
}

/// Empties the folder of files that were opened earlier.
pub fn clear_dir(path: &Path) -> io::Result<()> {
    match fs::symlink_metadata(path) {
        Ok(found) if found.is_dir() => fs::remove_dir_all(path)?,
        Ok(_) => fs::remove_file(path)?,
        Err(error) if error.kind() == io::ErrorKind::NotFound => {}
        Err(error) => return Err(error),
    }
    private_dir(path)
}

/// A new place for a file to be opened from. Each gets its own folder, so names never clash.
pub fn place_to_open(dir: &Path, name: &str) -> io::Result<PathBuf> {
    private_dir(dir)?;
    let own = tempfile::Builder::new().prefix("f").tempdir_in(dir)?.keep();
    fs::set_permissions(&own, fs::Permissions::from_mode(0o700))?;
    Ok(own.join(name))
}

/// Writes beside the target and then renames, so a half-written file never appears.
/// The new file is readable only by this user.
pub fn write_whole(target: &Path, content: &[u8]) -> io::Result<()> {
    let folder = target
        .parent()
        .ok_or_else(|| io::Error::from(io::ErrorKind::InvalidInput))?;
    let mut file = NamedTempFile::new_in(folder)?;
    io::Write::write_all(&mut file, content)?;
    file.as_file().sync_all()?;
    file.persist(target).map_err(|error| error.error)?;
    Ok(())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn mode(path: &Path) -> u32 {
        fs::metadata(path).unwrap().permissions().mode() & 0o777
    }

    #[test]
    fn names_lose_folders_and_tricks() {
        for (given, clean) in [
            ("resume.pdf", "resume.pdf"),
            ("Résumé 2027.pdf", "Résumé 2027.pdf"),
            ("../../.bashrc", "bashrc"),
            ("C:\\Users\\a\\cv.docx", "cv.docx"),
            ("/etc/passwd", "passwd"),
            ("draft\n.eml", "draft.eml"),
            ("cv\u{202e}fdp.exe", "cvfdp.exe"),
            ("a<b>:\"c\"|?*.csv", "abc.csv"),
            ("...", "file"),
            ("", "file"),
            ("folder/", "file"),
        ] {
            assert_eq!(clean_name(given), clean);
        }
    }

    #[test]
    fn long_names_keep_their_ending() {
        let name = clean_name(&format!("{}.pdf", "é".repeat(400)));
        assert!(name.len() <= LONGEST_NAME);
        assert!(name.ends_with("é.pdf"));
    }

    #[test]
    fn only_documents_open() {
        for name in ["a.eml", "a.PDF", "a.doc", "a.docx", "a.csv"] {
            assert_eq!(openable_name(name).unwrap(), name);
        }
        for name in [
            "a.sh",
            "a.desktop",
            "a.pdf.exe",
            "a.html",
            "a.zip",
            "pdf",
            ".pdf",
            "a.pdf\u{202e}.sh",
        ] {
            assert!(openable_name(name).is_err(), "{name} was accepted");
        }
    }

    #[test]
    fn opened_files_are_private_and_cleared() {
        let root = tempfile::tempdir().unwrap();
        let dir = root.path().join("opened");
        let first = place_to_open(&dir, "cv.pdf").unwrap();
        let second = place_to_open(&dir, "cv.pdf").unwrap();
        assert_ne!(first, second);
        write_whole(&first, b"made up").unwrap();
        assert_eq!(fs::read(&first).unwrap(), b"made up");
        assert_eq!(mode(&dir), 0o700);
        assert_eq!(mode(first.parent().unwrap()), 0o700);
        assert_eq!(mode(&first), 0o600);

        clear_dir(&dir).unwrap();
        assert_eq!(fs::read_dir(&dir).unwrap().count(), 0);
    }

    #[test]
    fn clearing_never_follows_a_link_out() {
        let root = tempfile::tempdir().unwrap();
        let outside = root.path().join("outside");
        fs::create_dir(&outside).unwrap();
        fs::write(outside.join("keep"), "x").unwrap();
        let dir = root.path().join("opened");
        std::os::unix::fs::symlink(&outside, &dir).unwrap();
        clear_dir(&dir).unwrap();
        assert!(outside.join("keep").exists());
        assert!(!dir.is_symlink());
    }
}
