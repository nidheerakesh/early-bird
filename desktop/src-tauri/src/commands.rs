//! What the screens can ask for. `src/lib/bridge/tauri.ts` is the other end.

use std::collections::HashMap;
use std::path::PathBuf;

use serde::Deserialize;
use serde_json::Value;
use tauri::ipc::{InvokeBody, Request};
use tauri::{AppHandle, State, WebviewWindow};
use tauri_plugin_dialog::DialogExt;
use tauri_plugin_notification::NotificationExt;
use tauri_plugin_opener::OpenerExt;

use crate::address::web_link;
use crate::engine::Engine;
use crate::failure::{Failure, Outcome};
use crate::files;
use crate::store::{OfflineCopy, Server};

type Pairs = Vec<(String, String)>;

#[tauri::command]
pub fn get_server(engine: State<Engine>) -> Outcome<Option<Server>> {
    engine.server()
}

#[tauri::command]
pub async fn set_server(engine: State<'_, Engine>, url: String) -> Outcome<Server> {
    engine.set_server(&url).await
}

#[tauri::command]
pub fn get_user(engine: State<Engine>) -> Outcome<Option<Value>> {
    engine.user()
}

#[tauri::command]
pub async fn sign_in(engine: State<'_, Engine>, email: String, password: String) -> Outcome<Value> {
    engine.sign_in(&email, &password).await
}

#[tauri::command]
pub async fn sign_out(engine: State<'_, Engine>) -> Outcome<()> {
    engine.sign_out().await
}

#[tauri::command]
pub async fn request(
    engine: State<'_, Engine>,
    method: String,
    path: String,
    query: Pairs,
    body: Option<Value>,
) -> Outcome<Value> {
    engine.request(&method, &path, &query, body).await
}

#[derive(Deserialize)]
struct Upload {
    path: String,
    name: String,
    kind: String,
    fields: HashMap<String, String>,
}

/// The file is the raw body of the call. The rest is percent-encoded JSON in a header, because
/// headers hold only plain characters.
#[tauri::command]
pub async fn upload(engine: State<'_, Engine>, request: Request<'_>) -> Outcome<Value> {
    let broken = || Failure::local("The file couldn't be read.");
    let about = request
        .headers()
        .get("x-upload")
        .and_then(|header| header.to_str().ok())
        .and_then(decode_percent)
        .and_then(|text| serde_json::from_str::<Upload>(&text).ok())
        .ok_or_else(broken)?;
    let content = match request.body() {
        InvokeBody::Raw(bytes) => bytes.clone(),
        // Tauri falls back to this when the web view can't send bytes as they are.
        InvokeBody::Json(value) => serde_json::from_value(value.clone()).map_err(|_| broken())?,
    };
    let fields = about.fields.into_iter().collect();
    engine
        .upload(&about.path, &about.name, &about.kind, content, fields)
        .await
}

fn decode_percent(text: &str) -> Option<String> {
    let mut bytes = Vec::with_capacity(text.len());
    let mut rest = text.as_bytes();
    while let [first, after @ ..] = rest {
        rest = after;
        if *first != b'%' {
            bytes.push(*first);
            continue;
        }
        let digits = std::str::from_utf8(rest.get(..2)?).ok()?;
        bytes.push(u8::from_str_radix(digits, 16).ok()?);
        rest = &rest[2..];
    }
    String::from_utf8(bytes).ok()
}

/// False when the user cancels.
#[tauri::command]
pub async fn save_file(
    engine: State<'_, Engine>,
    window: WebviewWindow,
    path: String,
    name: String,
    query: Pairs,
) -> Outcome<bool> {
    let (answer, answered) = tokio::sync::oneshot::channel();
    window
        .dialog()
        .file()
        .set_parent(&window)
        .set_file_name(files::clean_name(&name))
        .save_file(move |place| {
            let _ = answer.send(place);
        });
    let Some(place) = answered.await.ok().flatten() else {
        return Ok(false);
    };
    let place: PathBuf = place
        .into_path()
        .map_err(|_| Failure::local("The file can't be saved there. Choose another place."))?;
    let content = engine.download(&path, &query).await?;
    files::write_whole(&place, &content)?;
    Ok(true)
}

#[tauri::command]
pub async fn open_file(
    app: AppHandle,
    engine: State<'_, Engine>,
    path: String,
    name: String,
    query: Pairs,
) -> Outcome<()> {
    let place = engine.download_to_open(&path, &name, &query).await?;
    app.opener()
        .open_path(place.to_string_lossy(), None::<&str>)
        .map_err(|_| Failure::local("This computer has no app for this kind of file."))
}

#[tauri::command]
pub async fn open_link(app: AppHandle, url: String) -> Outcome<()> {
    app.opener()
        .open_url(web_link(&url)?, None::<&str>)
        .map_err(|_| Failure::local("Your browser couldn't be opened."))
}

#[tauri::command]
pub async fn sync(engine: State<'_, Engine>) -> Outcome<OfflineCopy> {
    engine.sync().await
}

#[tauri::command]
pub async fn read_offline(engine: State<'_, Engine>) -> Outcome<Option<OfflineCopy>> {
    engine.copy()
}

#[tauri::command]
pub async fn notify(app: AppHandle, title: String, body: String) -> Outcome<()> {
    app.notification()
        .builder()
        .title(plain(&title))
        .body(plain(&body))
        .show()
        .map_err(|_| Failure::local("The notification couldn't be shown."))
}

/// Some desktops read tags in a notification, and the words come from other people's pages.
fn plain(text: &str) -> String {
    text.chars()
        .filter(|c| !matches!(c, '<' | '>') && !c.is_control())
        .take(300)
        .collect()
}

#[tauri::command]
pub fn get_setting(engine: State<Engine>, key: String) -> Outcome<Option<String>> {
    engine.setting(&key)
}

#[tauri::command]
pub fn set_setting(engine: State<Engine>, key: String, value: String) -> Outcome<()> {
    engine.set_setting(&key, &value)
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn upload_details_are_decoded() {
        assert_eq!(decode_percent("a%20b%C3%A9").as_deref(), Some("a bé"));
        for broken in ["%", "%2", "%zz", "%ff"] {
            assert_eq!(decode_percent(broken), None);
        }
    }

    #[test]
    fn notifications_carry_no_tags() {
        assert_eq!(plain("<b>R&D</b>\n intern"), "bR&D/b intern");
    }
}
