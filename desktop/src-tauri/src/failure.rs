//! What can go wrong, in the three forms the screens know.

use serde::Serialize;
use serde_json::Value;

#[derive(Debug, Clone, PartialEq, Serialize)]
#[serde(tag = "kind", rename_all = "lowercase")]
pub enum Failure {
    /// The server could not be reached.
    Offline,
    /// The server answered with an error. The body is passed on as it came.
    Api { status: u16, body: Value },
    /// Something on this computer. The message can be shown as it is.
    Local { message: String },
}

pub type Outcome<T> = Result<T, Failure>;

impl Failure {
    pub fn local(message: impl Into<String>) -> Self {
        Self::Local {
            message: message.into(),
        }
    }
}

impl From<rusqlite::Error> for Failure {
    fn from(_: rusqlite::Error) -> Self {
        // The cause is left out because it can quote what was being saved.
        Self::local("The app couldn't read or write its files on this computer.")
    }
}

impl From<std::io::Error> for Failure {
    fn from(error: std::io::Error) -> Self {
        Self::local(match error.kind() {
            std::io::ErrorKind::PermissionDenied => {
                "This computer doesn't let the app write there. Choose another place."
            }
            std::io::ErrorKind::StorageFull => "This computer's disk is full.",
            _ => "The file couldn't be written.",
        })
    }
}
