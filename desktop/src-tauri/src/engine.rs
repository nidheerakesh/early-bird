//! The app's own work, apart from windows and dialogs: signing in, calling the API with the
//! saved token, and keeping the offline copy.

use std::path::PathBuf;
use std::time::Duration;

use reqwest::multipart::{Form, Part};
use reqwest::{Client, Method, Response, header};
use serde_json::{Value, json};
use tokio::sync::Mutex;

use crate::address::{api_url, parse_server};
use crate::failure::{Failure, Outcome};
use crate::store::{OfflineCopy, RESERVED_SETTINGS, Server, Store};
use crate::vault::{Token, Vault};
use crate::{files, http};

pub type Query = [(String, String)];

/// The server has its own, lower limits. This one keeps a wrong pick from filling the memory.
const LARGEST_UPLOAD: usize = 20 * 1024 * 1024;
const OPENINGS_PER_PAGE: usize = 500;
const MOST_PAGES: usize = 40;

#[derive(Default)]
struct Session {
    token: Option<Token>,
    /// Goes up whenever someone signs in or out. An answer that belongs to an earlier number
    /// arrived too late and must not change anything.
    number: u64,
}

enum Body {
    Empty,
    Json(Value),
    Form(Form),
}

pub struct Engine {
    client: Client,
    store: Store,
    vault: Vault,
    session: Mutex<Session>,
    syncing: Mutex<()>,
    /// Where files are put to be opened by other apps.
    opened: PathBuf,
    allow_local_http: bool,
}

impl Engine {
    pub fn new(
        store: Store,
        vault: Vault,
        opened: PathBuf,
        allow_local_http: bool,
    ) -> Outcome<Self> {
        if store.is_temporary()? {
            store.clear_private()?;
        }
        files::clear_dir(&opened)?;
        Ok(Self {
            client: http::client(),
            store,
            vault,
            session: Mutex::default(),
            syncing: Mutex::default(),
            opened,
            allow_local_http,
        })
    }

    // --- Server -------------------------------------------------------------

    pub fn server(&self) -> Outcome<Option<Server>> {
        let saved = self.store.server()?;
        // Checked again because a file on disk can be changed.
        Ok(saved.filter(|server| {
            parse_server(&server.url, self.allow_local_http).as_ref() == Ok(&server.url)
        }))
    }

    pub async fn set_server(&self, typed: &str) -> Outcome<Server> {
        let origin = parse_server(typed, self.allow_local_http)?;
        let server = self.check_health(&origin).await?;
        if self.server()?.is_none_or(|old| old.url != server.url) {
            // What it reports is about the old server only, and does not matter any more.
            let _ = self.sign_out().await;
        }
        self.store.set_server(&server)?;
        Ok(server)
    }

    async fn check_health(&self, origin: &str) -> Outcome<Server> {
        let not_ours = || {
            Failure::local(format!(
                "{origin} answered, but it isn't a server for this app. Check the address."
            ))
        };
        let response = self
            .client
            .get(api_url(origin, "/health", &[])?)
            .timeout(Duration::from_secs(20))
            .send()
            .await
            .map_err(|error| {
                Failure::local(if http::is_certificate_trouble(&error) {
                    format!(
                        "{origin} has no valid HTTPS certificate, so the app won't connect to it."
                    )
                } else {
                    format!("{origin} doesn't answer. Check the address and your connection.")
                })
            })?;
        if matches!(response.status().as_u16(), 502..=504) {
            return Err(Failure::local(format!(
                "{origin} is there, but the app's server isn't running. Try again later."
            )));
        }
        if !response.status().is_success() {
            return Err(not_ours());
        }
        let health = http::json(response).await.map_err(|_| not_ours())?;
        let text = |name: &str| {
            health[name]
                .as_str()
                .filter(|text| !text.is_empty() && text.len() <= 200)
                .map(str::to_owned)
                .ok_or_else(not_ours)
        };
        text("version")?;
        Ok(Server {
            url: origin.to_owned(),
            name: text("name")?,
            allowed_email_domain: text("allowed_email_domain")?,
        })
    }

    fn origin(&self) -> Outcome<String> {
        self.server()?
            .map(|server| server.url)
            .ok_or_else(|| Failure::local("Choose a server first."))
    }

    // --- Signing in and out -------------------------------------------------

    pub fn user(&self) -> Outcome<Option<Value>> {
        self.store.user()
    }

    pub async fn sign_in(&self, email: &str, password: &str) -> Outcome<Value> {
        let origin = self.origin()?;
        let request = self
            .client
            .post(api_url(&origin, "/auth/signin", &[])?)
            .timeout(http::FOR_ANSWERS)
            .header(header::CONTENT_TYPE, "application/json")
            .body(
                json!({
                    "email": email,
                    "password": password,
                    "client": "desktop",
                    "label": computer_label(),
                })
                .to_string(),
            );
        let mut answer = http::json(http::send(request).await?).await?;
        let user = answer["user"].take();
        let (Some(token), true) = (answer["token"].as_str(), user["id"].is_string()) else {
            return Err(Failure::local(
                "The server sent an answer the app can't read.",
            ));
        };
        let token = Token::new(token.to_owned());

        let mut session = self.session.lock().await;
        let temporary = self.vault.save(&origin, &token).await.is_err();
        self.store.begin(&user, temporary)?;
        session.token = Some(token);
        session.number += 1;
        Ok(user)
    }

    pub async fn sign_out(&self) -> Outcome<()> {
        let mut session = self.session.lock().await;
        let was_signed_in = self.store.user()?.is_some();
        let in_keyring = was_signed_in && !self.store.is_temporary()?;
        // What is private goes first, before anything that can wait or fail.
        self.store.clear_private()?;
        files::clear_dir(&self.opened)?;
        session.number += 1;
        let mut token = session.token.take();
        let Ok(origin) = self.origin() else {
            return Ok(());
        };
        let mut left_behind = false;
        if in_keyring {
            if token.is_none() {
                token = self.vault.load(&origin).await.unwrap_or_default();
            }
            left_behind = self.vault.delete(&origin).await.is_err();
        }
        drop(session);

        let mut ended = false;
        if let Some(token) = token {
            let request = self
                .client
                .post(api_url(&origin, "/auth/signout", &[])?)
                .timeout(http::FOR_GOODBYES)
                .bearer_auth(token.reveal());
            ended = matches!(
                http::send(request).await,
                Ok(_) | Err(Failure::Api { status: 401, .. })
            );
        }
        if left_behind && !ended {
            return Err(Failure::local(
                "You're signed out here, but the old sign-in couldn't be removed from this \
                 computer's keyring. End it under signed-in devices next time you sign in.",
            ));
        }
        Ok(())
    }

    /// The token and the number of the session it belongs to.
    async fn token(&self, origin: &str) -> Outcome<(Option<Token>, u64)> {
        let mut session = self.session.lock().await;
        if session.token.is_none() && self.store.user()?.is_some() {
            session.token = self.vault.load(origin).await.map_err(|_| Failure::Api {
                status: 401,
                body: json!({ "detail":
                    "Your sign-in couldn't be read from this computer's keyring. \
                     Unlock the keyring and start the app again, or sign in here." }),
            })?;
        }
        Ok((session.token.clone(), session.number))
    }

    /// The server no longer accepts this sign-in, so nothing private may stay behind.
    async fn end_session(&self, origin: &str, number: u64) -> Outcome<()> {
        let mut session = self.session.lock().await;
        if session.number != number {
            return Ok(());
        }
        session.token = None;
        session.number += 1;
        self.store.clear_private()?;
        files::clear_dir(&self.opened)?;
        // The token is worthless now, so a keyring that refuses does no harm.
        let _ = self.vault.delete(origin).await;
        Ok(())
    }

    // --- The API ------------------------------------------------------------

    async fn call(
        &self,
        method: Method,
        path: &str,
        query: &Query,
        body: Body,
        time: Duration,
    ) -> Outcome<(Response, u64)> {
        let origin = self.origin()?;
        let url = api_url(&origin, path, query)?;
        let is_about_signing_in = url.path().starts_with("/api/auth/");
        // Its answer holds the token, which must not reach the screens.
        if url.path().trim_end_matches('/') == "/api/auth/signin" {
            return Err(Failure::local("Signing in has its own way in."));
        }
        let (token, number) = self.token(&origin).await?;
        let mut request = self.client.request(method, url).timeout(time);
        if let Some(token) = &token {
            request = request.bearer_auth(token.reveal());
        }
        request = match body {
            Body::Empty => request,
            Body::Json(value) => request
                .header(header::CONTENT_TYPE, "application/json")
                .body(value.to_string()),
            Body::Form(form) => request.multipart(form),
        };
        match http::send(request).await {
            Err(Failure::Api { status: 401, body }) => {
                if !is_about_signing_in {
                    self.end_session(&origin, number).await?;
                }
                Err(Failure::Api { status: 401, body })
            }
            other => Ok((other?, number)),
        }
    }

    pub async fn request(
        &self,
        method: &str,
        path: &str,
        query: &Query,
        body: Option<Value>,
    ) -> Outcome<Value> {
        let method = match method {
            "GET" => Method::GET,
            "POST" => Method::POST,
            "PUT" => Method::PUT,
            "PATCH" => Method::PATCH,
            "DELETE" => Method::DELETE,
            _ => return Err(Failure::local("The app tried something it can't do.")),
        };
        let body = body.map_or(Body::Empty, Body::Json);
        let (response, number) = self
            .call(method, path, query, body, http::FOR_ANSWERS)
            .await?;
        let answer = http::json(response).await?;
        if path == "/me" || path.starts_with("/me/") {
            self.remember_user(&answer, number).await?;
        }
        Ok(answer)
    }

    /// Keeps the saved user up to date when an answer describes them.
    async fn remember_user(&self, answer: &Value, number: u64) -> Outcome<()> {
        let session = self.session.lock().await;
        let Some(saved) = self.store.user()? else {
            return Ok(());
        };
        let same_person = answer["id"].is_string() && answer["id"] == saved["id"];
        if session.number == number && same_person && answer["email"].is_string() {
            self.store.set_user(answer)?;
        }
        Ok(())
    }

    pub async fn upload(
        &self,
        path: &str,
        name: &str,
        kind: &str,
        content: Vec<u8>,
        fields: Vec<(String, String)>,
    ) -> Outcome<Value> {
        if content.len() > LARGEST_UPLOAD {
            return Err(Failure::local(
                "This file is too large. Choose one under 20 MB.",
            ));
        }
        let part = Part::bytes(content).file_name(files::clean_name(name));
        let kind = if kind.is_empty() {
            "application/octet-stream"
        } else {
            kind
        };
        let part = part
            .mime_str(kind)
            .map_err(|_| Failure::local("The app doesn't know this kind of file."))?;
        let form = fields
            .into_iter()
            .fold(Form::new().part("file", part), |form, (name, value)| {
                form.text(name, value)
            });
        let (response, _) = self
            .call(Method::POST, path, &[], Body::Form(form), http::FOR_FILES)
            .await?;
        http::json(response).await
    }

    pub async fn download(&self, path: &str, query: &Query) -> Outcome<Vec<u8>> {
        let (response, _) = self
            .call(Method::GET, path, query, Body::Empty, http::FOR_FILES)
            .await?;
        http::read(response, http::LARGEST_FILE).await
    }

    /// Downloads a file to where only this user can read it, ready to be opened.
    pub async fn download_to_open(
        &self,
        path: &str,
        name: &str,
        query: &Query,
    ) -> Outcome<PathBuf> {
        let name = files::openable_name(name)?;
        let (response, number) = self
            .call(Method::GET, path, query, Body::Empty, http::FOR_FILES)
            .await?;
        let content = http::read(response, http::LARGEST_FILE).await?;
        // Held while writing, so that signing out can't miss the file.
        let session = self.session.lock().await;
        if session.number != number {
            return Err(Failure::local("You signed out before the file was opened."));
        }
        let place = files::place_to_open(&self.opened, &name)?;
        files::write_whole(&place, &content)?;
        Ok(place)
    }

    // --- Offline copy and settings ------------------------------------------

    pub async fn sync(&self) -> Outcome<OfflineCopy> {
        let _one_at_a_time = self.syncing.lock().await;
        let mut openings = Vec::new();
        let mut started = None;
        for _ in 0..MOST_PAGES {
            let query = [
                ("show_all".to_owned(), "true".to_owned()),
                ("limit".to_owned(), OPENINGS_PER_PAGE.to_string()),
                ("offset".to_owned(), openings.len().to_string()),
            ];
            let (response, number) = self
                .call(
                    Method::GET,
                    "/openings",
                    &query,
                    Body::Empty,
                    http::FOR_ANSWERS,
                )
                .await?;
            started.get_or_insert(number);
            let mut page = http::json(response).await?;
            let total = page["total"].as_u64().unwrap_or_default() as usize;
            let items = list(page["items"].take())?;
            let is_last = items.is_empty() || openings.len() + items.len() >= total;
            openings.extend(items);
            if is_last {
                break;
            }
        }
        let (response, _) = self
            .call(
                Method::GET,
                "/applications",
                &[],
                Body::Empty,
                http::FOR_ANSWERS,
            )
            .await?;
        let applications = list(http::json(response).await?)?;

        let session = self.session.lock().await;
        if started != Some(session.number) || self.store.user()?.is_none() {
            return Err(Failure::local(
                "You signed out before the lists were saved.",
            ));
        }
        self.store.replace_copy(&openings, &applications)?;
        self.store
            .copy()?
            .ok_or_else(|| Failure::local("The lists couldn't be saved on this computer."))
    }

    pub fn copy(&self) -> Outcome<Option<OfflineCopy>> {
        self.store.copy()
    }

    pub fn setting(&self, name: &str) -> Outcome<Option<String>> {
        self.store.setting(name)
    }

    pub fn set_setting(&self, name: &str, value: &str) -> Outcome<()> {
        if name.starts_with(RESERVED_SETTINGS) {
            return Err(Failure::local("This setting can't be changed."));
        }
        self.store.set_setting(name, value)
    }
}

fn list(value: Value) -> Outcome<Vec<Value>> {
    match value {
        Value::Array(items) => Ok(items),
        _ => Err(Failure::local(
            "The server sent an answer the app can't read.",
        )),
    }
}

/// How this computer appears under signed-in devices, such as "Ubuntu 24.04.1 LTS".
/// The computer's own name is left out because it often holds the owner's.
fn computer_label() -> String {
    std::fs::read_to_string("/etc/os-release")
        .ok()
        .and_then(|text| {
            text.lines()
                .find_map(|line| line.strip_prefix("PRETTY_NAME="))
                .map(|name| name.trim_matches('"').chars().take(100).collect())
        })
        .unwrap_or_else(|| "Desktop app".to_owned())
}

#[cfg(test)]
mod tests;
