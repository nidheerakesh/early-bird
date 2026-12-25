//! Updates, for builds that were given an update address and a public key. Both come from an
//! extra configuration file at build time, and without them this does nothing. The plugin
//! installs only what is signed with the matching private key.

use std::time::Duration;

use tauri::{AppHandle, Runtime};
use tauri_plugin_dialog::{DialogExt, MessageDialogButtons, MessageDialogKind};
use tauri_plugin_updater::{Update, UpdaterExt};

const FIRST_LOOK: Duration = Duration::from_secs(15);
const BETWEEN_LOOKS: Duration = Duration::from_secs(24 * 60 * 60);

pub fn are_configured(config: &tauri::Config) -> bool {
    config.plugins.0.contains_key("updater")
}

pub fn watch<R: Runtime>(app: AppHandle<R>) {
    tauri::async_runtime::spawn(async move {
        let mut declined = None;
        tokio::time::sleep(FIRST_LOOK).await;
        loop {
            // A failed look is normal while offline. The next one comes tomorrow.
            if let Some(update) = look(&app).await
                && declined.as_ref() != Some(&update.version)
            {
                if ask(&app, &update.version).await {
                    install(&app, update).await;
                } else {
                    declined = Some(update.version);
                }
            }
            tokio::time::sleep(BETWEEN_LOOKS).await;
        }
    });
}

async fn look<R: Runtime>(app: &AppHandle<R>) -> Option<Update> {
    app.updater().ok()?.check().await.ok()?
}

async fn ask<R: Runtime>(app: &AppHandle<R>, version: &str) -> bool {
    let (answer, answered) = tokio::sync::oneshot::channel();
    app.dialog()
        .message(format!(
            "Version {version} is ready. The app restarts after installing it."
        ))
        .title("Update available")
        .buttons(MessageDialogButtons::OkCancelCustom(
            "Install".into(),
            "Not now".into(),
        ))
        .show(move |yes| {
            let _ = answer.send(yes);
        });
    answered.await.unwrap_or(false)
}

async fn install<R: Runtime>(app: &AppHandle<R>, update: Update) {
    if update.download_and_install(|_, _| {}, || {}).await.is_ok() {
        app.restart();
    }
    app.dialog()
        .message("The update couldn't be installed. The version you have keeps working.")
        .title("Update not installed")
        .kind(MessageDialogKind::Warning)
        .show(|_| {});
}
