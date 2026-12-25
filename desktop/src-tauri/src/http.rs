//! Talking to the server: time limits, size limits, and what each kind of trouble means.

use std::error::Error;
use std::time::Duration;

use reqwest::redirect::Policy;
use reqwest::{Client, RequestBuilder, Response, StatusCode, tls};
use serde_json::Value;

use crate::address::ALLOW_LOCAL_HTTP;
use crate::failure::{Failure, Outcome};

/// Lists of thousands of openings fit well within this.
const LARGEST_JSON: usize = 50 * 1024 * 1024;
const LARGEST_ERROR: usize = 1024 * 1024;
/// A full export holds every resume of one user.
pub const LARGEST_FILE: usize = 200 * 1024 * 1024;

pub const FOR_ANSWERS: Duration = Duration::from_secs(60);
pub const FOR_FILES: Duration = Duration::from_secs(600);
pub const FOR_GOODBYES: Duration = Duration::from_secs(5);

pub fn client() -> Client {
    Client::builder()
        .https_only(!ALLOW_LOCAL_HTTP)
        .tls_version_min(tls::Version::TLS_1_2)
        // The API never redirects. Following one could carry the token to another server.
        .redirect(Policy::none())
        .referer(false)
        .connect_timeout(Duration::from_secs(10))
        .read_timeout(Duration::from_secs(30))
        .user_agent(concat!(
            env!("CARGO_PKG_NAME"),
            "/",
            env!("CARGO_PKG_VERSION")
        ))
        .build()
        .expect("the settings above are valid")
}

/// Sends a request. Only a success comes back as a response.
pub async fn send(request: RequestBuilder) -> Outcome<Response> {
    let response = request.send().await.map_err(|_| Failure::Offline)?;
    let status = response.status();
    if status.is_success() {
        return Ok(response);
    }
    if status.is_redirection() {
        return Err(Failure::local(
            "The server sent the app to another address, and the app doesn't follow that.",
        ));
    }
    let body = match read(response, LARGEST_ERROR).await {
        Ok(bytes) => serde_json::from_slice(&bytes).unwrap_or(Value::Null),
        Err(_) => Value::Null,
    };
    // The proxy in front of the server says these while the server itself is down. The server
    // can say 503 too, for example when no email can be sent, and then it explains why.
    let is_down = matches!(
        status,
        StatusCode::BAD_GATEWAY | StatusCode::SERVICE_UNAVAILABLE | StatusCode::GATEWAY_TIMEOUT
    );
    if is_down && !body["detail"].is_string() {
        return Err(Failure::Offline);
    }
    Err(Failure::Api {
        status: status.as_u16(),
        body,
    })
}

pub async fn read(mut response: Response, limit: usize) -> Outcome<Vec<u8>> {
    let too_large = || Failure::local("The server sent more than the app accepts.");
    if response
        .content_length()
        .is_some_and(|size| size > limit as u64)
    {
        return Err(too_large());
    }
    let mut bytes = Vec::new();
    while let Some(chunk) = response.chunk().await.map_err(|_| Failure::Offline)? {
        if bytes.len() + chunk.len() > limit {
            return Err(too_large());
        }
        bytes.extend_from_slice(&chunk);
    }
    Ok(bytes)
}

/// The answer as JSON, or null when there is none.
pub async fn json(response: Response) -> Outcome<Value> {
    let bytes = read(response, LARGEST_JSON).await?;
    if bytes.is_empty() {
        return Ok(Value::Null);
    }
    serde_json::from_slice(&bytes)
        .map_err(|_| Failure::local("The server sent an answer the app can't read."))
}

/// Whether the connection failed because the server's certificate is not trusted.
pub fn is_certificate_trouble(error: &reqwest::Error) -> bool {
    let mut cause: Option<&dyn Error> = Some(error);
    while let Some(current) = cause {
        if current.to_string().contains("certificate") {
            return true;
        }
        cause = current.source();
    }
    false
}
