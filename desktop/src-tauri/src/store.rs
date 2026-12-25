//! What the app keeps on this computer: the server, the user, the last synced lists and small
//! settings. The sign-in token is never here; it lives in the system keyring.

use std::fs::{self, OpenOptions};
use std::os::unix::fs::{OpenOptionsExt, PermissionsExt};
use std::path::Path;
use std::sync::{Mutex, MutexGuard, PoisonError};

use rusqlite::{Connection, ErrorCode, OptionalExtension, Transaction, params};
use serde::{Deserialize, Serialize, de::DeserializeOwned};
use serde_json::Value;

use crate::failure::Outcome;
use crate::files::private_dir;

/// Settings under this name belong to the signed-in user and go when they sign out.
const USER_SETTINGS: &str = "user.";
/// Set when there was no keyring, so the sign-in ends with this run of the app.
const TEMPORARY: &str = "session.temporary";
/// Names the screens may read but not write.
pub const RESERVED_SETTINGS: &str = "session.";

const TABLES: &str = "
    CREATE TABLE IF NOT EXISTS facts (name TEXT PRIMARY KEY, value TEXT NOT NULL) STRICT;
    CREATE TABLE IF NOT EXISTS settings (name TEXT PRIMARY KEY, value TEXT NOT NULL) STRICT;
    CREATE TABLE IF NOT EXISTS openings (
        place INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE, data TEXT NOT NULL) STRICT;
    CREATE TABLE IF NOT EXISTS applications (
        place INTEGER PRIMARY KEY, id TEXT NOT NULL UNIQUE, data TEXT NOT NULL) STRICT;
";

#[derive(Debug, Clone, PartialEq, Serialize, Deserialize)]
#[serde(rename_all = "camelCase")]
pub struct Server {
    pub url: String,
    pub name: String,
    pub allowed_email_domain: String,
}

#[derive(Debug, Clone, PartialEq, Serialize)]
#[serde(rename_all = "camelCase")]
pub struct OfflineCopy {
    pub synced_at: String,
    pub openings: Vec<Value>,
    pub applications: Vec<Value>,
}

pub struct Store(Mutex<Connection>);

impl Store {
    pub fn open(path: &Path) -> Outcome<Self> {
        if let Some(folder) = path.parent() {
            private_dir(folder)?;
        }
        let connection = match connect(path) {
            // It is only a copy, so a damaged file is replaced instead of blocking the app.
            Err(error) if is_damaged(&error) => {
                fs::remove_file(path)?;
                connect(path)?
            }
            other => other?,
        };
        Ok(Self(Mutex::new(connection)))
    }

    fn lock(&self) -> MutexGuard<'_, Connection> {
        self.0.lock().unwrap_or_else(PoisonError::into_inner)
    }

    pub fn server(&self) -> Outcome<Option<Server>> {
        fact(&self.lock(), "server")
    }

    pub fn set_server(&self, server: &Server) -> Outcome<()> {
        set_fact(&self.lock(), "server", server)
    }

    pub fn user(&self) -> Outcome<Option<Value>> {
        fact(&self.lock(), "user")
    }

    /// Updates what is known about the person who is already signed in.
    pub fn set_user(&self, user: &Value) -> Outcome<()> {
        set_fact(&self.lock(), "user", user)
    }

    /// Starts afresh for this person. Nothing of whoever was signed in before stays.
    pub fn begin(&self, user: &Value, temporary: bool) -> Outcome<()> {
        let mut connection = self.lock();
        let change = connection.transaction()?;
        clear(&change)?;
        set_fact(&change, "user", user)?;
        if temporary {
            change.execute(
                "INSERT INTO settings (name, value) VALUES (?1, 'yes')",
                [TEMPORARY],
            )?;
        }
        Ok(change.commit()?)
    }

    pub fn is_temporary(&self) -> Outcome<bool> {
        Ok(self.setting(TEMPORARY)?.is_some())
    }

    /// Deletes everything personal. The server's address and the device's settings stay.
    pub fn clear_private(&self) -> Outcome<()> {
        let mut connection = self.lock();
        let change = connection.transaction()?;
        clear(&change)?;
        Ok(change.commit()?)
    }

    /// Swaps the whole copy at once: a failure leaves the previous one as it was.
    pub fn replace_copy(&self, openings: &[Value], applications: &[Value]) -> Outcome<()> {
        let mut connection = self.lock();
        let change = connection.transaction()?;
        fill(&change, "openings", openings)?;
        fill(&change, "applications", applications)?;
        change.execute(
            "INSERT OR REPLACE INTO facts (name, value)
             VALUES ('synced_at', json_quote(strftime('%Y-%m-%dT%H:%M:%fZ', 'now')))",
            [],
        )?;
        Ok(change.commit()?)
    }

    pub fn copy(&self) -> Outcome<Option<OfflineCopy>> {
        let connection = self.lock();
        let Some(synced_at) = fact(&connection, "synced_at")? else {
            return Ok(None);
        };
        Ok(Some(OfflineCopy {
            synced_at,
            openings: rows(&connection, "openings")?,
            applications: rows(&connection, "applications")?,
        }))
    }

    pub fn setting(&self, name: &str) -> Outcome<Option<String>> {
        Ok(self
            .lock()
            .query_row(
                "SELECT value FROM settings WHERE name = ?1",
                [name],
                |row| row.get(0),
            )
            .optional()?)
    }

    pub fn set_setting(&self, name: &str, value: &str) -> Outcome<()> {
        self.lock().execute(
            "INSERT OR REPLACE INTO settings (name, value) VALUES (?1, ?2)",
            [name, value],
        )?;
        Ok(())
    }
}

fn connect(path: &Path) -> rusqlite::Result<Connection> {
    // Created here first so the file is never readable by others, not even for a moment.
    let _ = OpenOptions::new()
        .create(true)
        .append(true)
        .mode(0o600)
        .open(path);
    let _ = fs::set_permissions(path, fs::Permissions::from_mode(0o600));
    let connection = Connection::open(path)?;
    // Deleted rows are overwritten, so signing out leaves nothing to recover from the file.
    connection.execute_batch("PRAGMA secure_delete = ON;")?;
    connection.execute_batch(TABLES)?;
    Ok(connection)
}

fn is_damaged(error: &rusqlite::Error) -> bool {
    matches!(
        error.sqlite_error_code(),
        Some(ErrorCode::NotADatabase | ErrorCode::DatabaseCorrupt)
    )
}

fn clear(change: &Transaction) -> rusqlite::Result<()> {
    change.execute_batch(
        "DELETE FROM openings; DELETE FROM applications;
         DELETE FROM facts WHERE name <> 'server';",
    )?;
    change.execute(
        "DELETE FROM settings WHERE substr(name, 1, length(?1)) = ?1 OR name = ?2",
        [USER_SETTINGS, TEMPORARY],
    )?;
    Ok(())
}

fn fact<T: DeserializeOwned>(connection: &Connection, name: &str) -> Outcome<Option<T>> {
    let text: Option<String> = connection
        .query_row("SELECT value FROM facts WHERE name = ?1", [name], |row| {
            row.get(0)
        })
        .optional()?;
    Ok(text.and_then(|text| serde_json::from_str(&text).ok()))
}

fn set_fact(connection: &Connection, name: &str, value: &impl Serialize) -> Outcome<()> {
    connection.execute(
        "INSERT OR REPLACE INTO facts (name, value) VALUES (?1, ?2)",
        params![name, serde_json::json!(value).to_string()],
    )?;
    Ok(())
}

fn fill(change: &Transaction, table: &str, items: &[Value]) -> rusqlite::Result<()> {
    change.execute(&format!("DELETE FROM {table}"), [])?;
    // The same row can come twice when the list shifts between two pages. The first one counts.
    let mut insert = change.prepare(&format!(
        "INSERT OR IGNORE INTO {table} (id, data) VALUES (?1, ?2)"
    ))?;
    for item in items {
        if let Some(id) = item["id"].as_str() {
            insert.execute([id, &item.to_string()])?;
        }
    }
    Ok(())
}

fn rows(connection: &Connection, table: &str) -> rusqlite::Result<Vec<Value>> {
    let mut select = connection.prepare(&format!("SELECT data FROM {table} ORDER BY place"))?;
    let texts = select.query_map([], |row| row.get::<_, String>(0))?;
    texts
        .filter_map(|text| match text {
            Ok(text) => serde_json::from_str(&text).ok().map(Ok),
            Err(error) => Some(Err(error)),
        })
        .collect()
}

#[cfg(test)]
mod tests {
    use serde_json::json;

    use super::*;

    fn store() -> (tempfile::TempDir, Store) {
        let dir = tempfile::tempdir().unwrap();
        let store = Store::open(&dir.path().join("data/offline.sqlite3")).unwrap();
        (dir, store)
    }

    fn server() -> Server {
        Server {
            url: "https://tracker.example".into(),
            name: "Tracker".into(),
            allowed_email_domain: "college.example".into(),
        }
    }

    #[test]
    fn the_file_is_readable_only_by_its_owner() {
        let (dir, store) = store();
        store.replace_copy(&[json!({"id": "1"})], &[]).unwrap();
        let mode = |path: &Path| fs::metadata(path).unwrap().permissions().mode() & 0o777;
        assert_eq!(mode(&dir.path().join("data")), 0o700);
        assert_eq!(mode(&dir.path().join("data/offline.sqlite3")), 0o600);
    }

    #[test]
    fn the_copy_keeps_its_order_and_replaces_the_old_one() {
        let (_dir, store) = store();
        assert_eq!(store.copy().unwrap(), None);
        store
            .replace_copy(
                &[
                    json!({"id": "b", "n": 1}),
                    json!({"id": "a"}),
                    json!({"id": "b", "n": 2}),
                ],
                &[json!({"id": "x"})],
            )
            .unwrap();
        let copy = store.copy().unwrap().unwrap();
        assert_eq!(
            copy.openings,
            [json!({"id": "b", "n": 1}), json!({"id": "a"})]
        );
        assert_eq!(copy.applications, [json!({"id": "x"})]);
        assert!(copy.synced_at.ends_with('Z') && copy.synced_at.contains('T'));

        store.replace_copy(&[], &[]).unwrap();
        let copy = store.copy().unwrap().unwrap();
        assert!(copy.openings.is_empty() && copy.applications.is_empty());
    }

    #[test]
    fn a_failed_swap_keeps_the_previous_copy() {
        let (_dir, store) = store();
        store.replace_copy(&[json!({"id": "a"})], &[]).unwrap();
        store
            .lock()
            .execute_batch(
                "CREATE TRIGGER full BEFORE INSERT ON applications
                 BEGIN SELECT RAISE(ABORT, 'full'); END;",
            )
            .unwrap();
        // OR IGNORE does not swallow this, as it would a repeated id.
        assert!(store.replace_copy(&[], &[json!({"id": "x"})]).is_err());
        assert_eq!(
            store.copy().unwrap().unwrap().openings,
            [json!({"id": "a"})]
        );
    }

    #[test]
    fn signing_out_leaves_nothing_personal_in_the_file() {
        let (dir, store) = store();
        store.set_server(&server()).unwrap();
        store
            .begin(&json!({"id": "u", "email": "asha@college.example"}), true)
            .unwrap();
        store
            .replace_copy(
                &[json!({"id": "1", "organisation": "Example Labs"})],
                &[json!({"id": "2", "notes": "ask about the referral"})],
            )
            .unwrap();
        store.set_setting("user.alerts", "[]").unwrap();
        store.set_setting("userland", "kept").unwrap();
        store.set_setting("theme", "dark").unwrap();
        assert!(store.is_temporary().unwrap());

        store.clear_private().unwrap();

        assert_eq!(store.user().unwrap(), None);
        assert_eq!(store.copy().unwrap(), None);
        assert_eq!(store.setting("user.alerts").unwrap(), None);
        assert!(!store.is_temporary().unwrap());
        assert_eq!(store.setting("theme").unwrap().as_deref(), Some("dark"));
        assert_eq!(store.setting("userland").unwrap().as_deref(), Some("kept"));
        assert_eq!(store.server().unwrap(), Some(server()));
        drop(store);
        for file in fs::read_dir(dir.path().join("data")).unwrap() {
            let bytes = fs::read(file.unwrap().path()).unwrap();
            let text = String::from_utf8_lossy(&bytes);
            for word in ["asha", "referral", "Example Labs"] {
                assert!(!text.contains(word), "{word} is still in the file");
            }
        }
    }

    #[test]
    fn it_survives_a_restart_and_a_damaged_file() {
        let dir = tempfile::tempdir().unwrap();
        let path = dir.path().join("offline.sqlite3");
        Store::open(&path).unwrap().set_server(&server()).unwrap();
        assert_eq!(
            Store::open(&path).unwrap().server().unwrap(),
            Some(server())
        );

        fs::write(
            &path,
            "this is not a database, only some text that is long enough",
        )
        .unwrap();
        assert_eq!(Store::open(&path).unwrap().server().unwrap(), None);
    }
}
