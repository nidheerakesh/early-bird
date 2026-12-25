mod address;
mod commands;
mod engine;
mod failure;
mod files;
mod http;
mod store;
mod updates;
mod vault;

use tauri::plugin::TauriPlugin;
use tauri::{App, Manager, Runtime, Url};

pub fn run() {
    let context = tauri::generate_context!();
    let has_updates = updates::are_configured(context.config());

    let mut app = tauri::Builder::default()
        // First, so that a second start ends before it touches any file.
        .plugin(tauri_plugin_single_instance::init(|app, _, _| {
            if let Some(window) = app.get_webview_window("main") {
                let _ = window.unminimize();
                let _ = window.set_focus();
            }
        }))
        .plugin(stay_home())
        .plugin(tauri_plugin_notification::init())
        .plugin(
            tauri_plugin_opener::Builder::new()
                .open_js_links_on_click(false)
                .build(),
        )
        .plugin(tauri_plugin_dialog::init());
    if has_updates {
        app = app.plugin(tauri_plugin_updater::Builder::new().build());
    }
    app.setup(move |app| {
        app.manage(open_engine(app)?);
        if has_updates {
            updates::watch(app.handle().clone());
        }
        Ok(())
    })
    .invoke_handler(tauri::generate_handler![
        commands::get_server,
        commands::set_server,
        commands::get_user,
        commands::sign_in,
        commands::sign_out,
        commands::request,
        commands::upload,
        commands::save_file,
        commands::open_file,
        commands::open_link,
        commands::sync,
        commands::read_offline,
        commands::notify,
        commands::get_setting,
        commands::set_setting,
    ])
    .run(context)
    .expect("the app could not start");
}

fn open_engine<R: Runtime>(app: &App<R>) -> Result<engine::Engine, Box<dyn std::error::Error>> {
    let data = app.path().app_data_dir()?;
    let opened = app.path().app_cache_dir()?.join("opened");
    let vault = vault::Vault::System(app.config().identifier.clone());
    store::Store::open(&data.join("offline.sqlite3"))
        .and_then(|store| engine::Engine::new(store, vault, opened, address::ALLOW_LOCAL_HTTP))
        .map_err(|failure| format!("{failure:?}").into())
}

/// The window shows only the app's own screens. A link that slipped through can't replace them.
fn stay_home<R: Runtime>() -> TauriPlugin<R> {
    tauri::plugin::Builder::new("stay-home")
        .on_navigation(|_, url| is_home(url))
        .build()
}

fn is_home(url: &Url) -> bool {
    match (url.scheme(), url.host_str()) {
        ("tauri", Some("localhost")) => true,
        ("http" | "https", Some("tauri.localhost")) => true,
        ("http", Some("localhost")) => cfg!(debug_assertions) && url.port() == Some(1420),
        ("about", _) => url.path() == "blank",
        _ => false,
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn the_window_never_leaves_the_app() {
        for home in [
            "tauri://localhost/",
            "tauri://localhost/index.html#/openings",
        ] {
            assert!(is_home(&Url::parse(home).unwrap()));
        }
        for away in [
            "https://jobs.example/",
            "http://localhost:8000/",
            "file:///etc/passwd",
            "data:text/html,x",
            "tauri://other/",
        ] {
            assert!(!is_home(&Url::parse(away).unwrap()), "{away} was accepted");
        }
    }
}
