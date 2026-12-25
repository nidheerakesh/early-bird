//! The engine against a small made-up server on this computer.

use std::sync::{Arc, Mutex as StdMutex};

use serde_json::json;
use tokio::io::{AsyncReadExt, AsyncWriteExt};
use tokio::net::TcpListener;

use super::*;

#[derive(Debug, Clone)]
struct Seen {
    method: String,
    target: String,
    head: String,
    body: String,
}

impl Seen {
    fn token(&self) -> Option<&str> {
        self.head
            .lines()
            .find_map(|line| line.strip_prefix("authorization: Bearer "))
    }
}

type Answer = (u16, String);
type Handler = dyn Fn(&Seen) -> Answer + Send + Sync;

struct FakeServer {
    url: String,
    seen: Arc<StdMutex<Vec<Seen>>>,
    task: tokio::task::JoinHandle<()>,
}

impl FakeServer {
    async fn start(handler: impl Fn(&Seen) -> Answer + Send + Sync + 'static) -> Self {
        let listener = TcpListener::bind("127.0.0.1:0").await.unwrap();
        let url = format!("http://{}", listener.local_addr().unwrap());
        let seen = Arc::new(StdMutex::new(Vec::new()));
        let handler: Arc<Handler> = Arc::new(handler);
        let log = seen.clone();
        let task = tokio::spawn(async move {
            while let Ok((mut stream, _)) = listener.accept().await {
                let (handler, log) = (handler.clone(), log.clone());
                tokio::spawn(async move {
                    let mut bytes = Vec::new();
                    let (head, length, start) = loop {
                        let mut chunk = [0; 4096];
                        let size = stream.read(&mut chunk).await.unwrap();
                        if size == 0 {
                            return;
                        }
                        bytes.extend_from_slice(&chunk[..size]);
                        if let Some(end) = bytes.windows(4).position(|w| w == b"\r\n\r\n") {
                            let head = String::from_utf8(bytes[..end].to_vec()).unwrap();
                            let length = head
                                .lines()
                                .find_map(|line| line.strip_prefix("content-length: "))
                                .map_or(0, |length| length.parse().unwrap());
                            break (head, length, end + 4);
                        }
                    };
                    while bytes.len() < start + length {
                        let mut chunk = [0; 4096];
                        let size = stream.read(&mut chunk).await.unwrap();
                        bytes.extend_from_slice(&chunk[..size]);
                    }
                    let mut first = head.split(' ');
                    let seen = Seen {
                        method: first.next().unwrap().to_owned(),
                        target: first.next().unwrap().to_owned(),
                        body: String::from_utf8_lossy(&bytes[start..]).into_owned(),
                        head,
                    };
                    log.lock().unwrap().push(seen.clone());
                    let (status, body) = handler(&seen);
                    let extra = if (300..400).contains(&status) {
                        format!("location: {body}\r\n")
                    } else {
                        String::new()
                    };
                    let answer = format!(
                        "HTTP/1.1 {status} X\r\n{extra}content-length: {}\r\nconnection: close\r\n\r\n{body}",
                        body.len()
                    );
                    let _ = stream.write_all(answer.as_bytes()).await;
                });
            }
        });
        Self { url, seen, task }
    }

    fn seen(&self) -> Vec<Seen> {
        self.seen.lock().unwrap().clone()
    }

    fn stop(&self) {
        self.task.abort();
    }
}

fn health() -> Answer {
    let health = json!({
        "name": "Tracker", "version": "0.1.0",
        "allowed_email_domain": "college.example", "alerts_available": true
    });
    (200, health.to_string())
}

fn user() -> Value {
    json!({"id": "u1", "email": "asha@college.example", "role": "student"})
}

/// Answers like the real server for the made-up user Asha.
fn working(seen: &Seen) -> Answer {
    let path = seen.target.split('?').next().unwrap();
    match (seen.method.as_str(), path) {
        ("GET", "/api/health") => health(),
        ("POST", "/api/auth/signin") => (
            200,
            json!({"token": "made-up-token", "user": user()}).to_string(),
        ),
        ("POST", "/api/auth/signout") => (204, String::new()),
        _ if seen.token() != Some("made-up-token") => {
            (401, json!({"detail": "Sign in to continue"}).to_string())
        }
        ("GET", "/api/openings") => {
            let offset: usize = seen
                .target
                .rsplit_once("offset=")
                .map_or(0, |(_, offset)| offset.parse().unwrap());
            let items: Vec<_> = (offset..1100.min(offset + 500))
                .map(|n| json!({"id": format!("o{n}")}))
                .collect();
            (
                200,
                json!({"items": items, "total": 1100, "hidden_ineligible": 0}).to_string(),
            )
        }
        ("GET", "/api/applications") => (200, json!([{"id": "a1", "status": "saved"}]).to_string()),
        _ => (200, json!({"ok": true}).to_string()),
    }
}

struct Desk {
    dir: tempfile::TempDir,
    engine: Engine,
}

fn desk_in(dir: tempfile::TempDir, vault: Vault) -> Desk {
    let store = Store::open(&dir.path().join("offline.sqlite3")).unwrap();
    let engine = Engine::new(store, vault, dir.path().join("opened"), true).unwrap();
    Desk { dir, engine }
}

fn desk() -> Desk {
    desk_in(
        tempfile::tempdir().unwrap(),
        Vault::Fake(Default::default()),
    )
}

async fn signed_in(server: &FakeServer) -> Desk {
    let desk = desk();
    desk.engine.set_server(&server.url).await.unwrap();
    desk.engine
        .sign_in("asha@college.example", "correct horse")
        .await
        .unwrap();
    desk
}

fn message(outcome: Outcome<impl std::fmt::Debug>) -> String {
    match outcome.unwrap_err() {
        Failure::Local { message } => message,
        other => panic!("unexpected {other:?}"),
    }
}

#[tokio::test]
async fn a_server_is_saved_only_after_it_answers_like_one() {
    let desk = desk();
    for (status, body) in [
        (200, "<html>hello</html>".to_owned()),
        (200, "{}".to_owned()),
        (200, json!({"name": "x", "version": "1"}).to_string()),
        (
            200,
            json!({"name": 5, "version": "1", "allowed_email_domain": "a"}).to_string(),
        ),
        (404, "{}".to_owned()),
        (302, "https://other.example/".to_owned()),
    ] {
        let wrong = FakeServer::start(move |_| (status, body.clone())).await;
        assert!(message(desk.engine.set_server(&wrong.url).await).contains("isn't a server"));
        assert_eq!(desk.engine.server().unwrap(), None);
    }
    let down = FakeServer::start(|_| (502, String::new())).await;
    assert!(message(desk.engine.set_server(&down.url).await).contains("isn't running"));
    let gone = message(desk.engine.set_server("http://127.0.0.1:1").await);
    assert!(gone.contains("doesn't answer"));

    let right = FakeServer::start(working).await;
    let server = desk
        .engine
        .set_server(&format!("{}/", right.url))
        .await
        .unwrap();
    assert_eq!(server.url, right.url);
    assert_eq!(server.allowed_email_domain, "college.example");
    assert_eq!(desk.engine.server().unwrap(), Some(server));
}

#[tokio::test]
async fn signing_in_keeps_the_token_in_the_keyring_only() {
    let server = FakeServer::start(working).await;
    let desk = signed_in(&server).await;

    assert_eq!(desk.engine.user().unwrap(), Some(user()));
    let kept = desk.engine.vault.load(&server.url).await.unwrap();
    assert_eq!(kept, Some(Token::new("made-up-token".into())));
    assert_eq!(desk.engine.setting("session.temporary").unwrap(), None);
    let file = std::fs::read(desk.dir.path().join("offline.sqlite3")).unwrap();
    assert!(!String::from_utf8_lossy(&file).contains("made-up-token"));

    desk.engine
        .request("GET", "/profile", &[], None)
        .await
        .unwrap();
    let seen = server.seen();
    assert_eq!(seen.last().unwrap().token(), Some("made-up-token"));
    let sent: Value = serde_json::from_str(&seen[1].body).unwrap();
    assert_eq!(sent["client"], "desktop");
    assert!(sent["label"].is_string());
}

#[tokio::test]
async fn the_token_never_reaches_the_screens() {
    let server = FakeServer::start(working).await;
    let desk = signed_in(&server).await;
    for path in ["/auth/signin", "/auth/signin/", "/auth/signin?x=1"] {
        let answer = desk
            .engine
            .request("POST", path, &[], Some(json!({})))
            .await;
        assert!(answer.is_err(), "{path} was allowed");
    }
}

#[tokio::test]
async fn a_restart_uses_the_token_from_the_keyring() {
    let server = FakeServer::start(working).await;
    let Desk { dir, engine } = signed_in(&server).await;
    let Engine { vault, store, .. } = engine;
    drop(store);
    let desk = desk_in(dir, vault);
    assert_eq!(desk.engine.user().unwrap(), Some(user()));
    desk.engine.sync().await.unwrap();
}

#[tokio::test]
async fn without_a_keyring_the_sign_in_lasts_for_this_run() {
    let server = FakeServer::start(working).await;
    let desk = desk_in(tempfile::tempdir().unwrap(), Vault::Missing);
    desk.engine.set_server(&server.url).await.unwrap();
    desk.engine
        .sign_in("asha@college.example", "x")
        .await
        .unwrap();
    let flag = desk.engine.setting("session.temporary").unwrap();
    assert_eq!(flag.as_deref(), Some("yes"));
    assert!(desk.engine.set_setting("session.temporary", "").is_err());
    desk.engine.sync().await.unwrap();

    let Desk { dir, engine } = desk;
    drop(engine);
    let desk = desk_in(dir, Vault::Missing);
    assert_eq!(desk.engine.user().unwrap(), None);
    assert_eq!(desk.engine.copy().unwrap(), None);
    assert!(desk.engine.server().unwrap().is_some());
}

#[tokio::test]
async fn a_locked_keyring_asks_for_a_new_sign_in_but_deletes_nothing() {
    let server = FakeServer::start(working).await;
    let Desk { dir, engine } = signed_in(&server).await;
    engine.sync().await.unwrap();
    drop(engine);
    let desk = desk_in(dir, Vault::Missing);
    let answer = desk.engine.request("GET", "/me", &[], None).await;
    assert!(matches!(answer, Err(Failure::Api { status: 401, .. })));
    assert!(desk.engine.copy().unwrap().is_some());
}

#[tokio::test]
async fn an_ended_sign_in_leaves_nothing_private() {
    let server = FakeServer::start(|seen| match seen.target.as_str() {
        "/api/me/sessions" => (
            401,
            json!({"detail": "Your sign-in has ended."}).to_string(),
        ),
        _ => working(seen),
    })
    .await;
    let desk = signed_in(&server).await;
    desk.engine.sync().await.unwrap();
    let opened = desk
        .engine
        .download_to_open("/resumes/1/file", "cv.pdf", &[])
        .await
        .unwrap();
    assert!(opened.exists());

    let answer = desk.engine.request("GET", "/me/sessions", &[], None).await;

    let expected = Failure::Api {
        status: 401,
        body: json!({"detail": "Your sign-in has ended."}),
    };
    assert_eq!(answer, Err(expected));
    assert_eq!(desk.engine.user().unwrap(), None);
    assert_eq!(desk.engine.copy().unwrap(), None);
    assert_eq!(desk.engine.vault.load(&server.url).await.unwrap(), None);
    assert!(!opened.exists());
    assert!(desk.engine.server().unwrap().is_some());
}

#[tokio::test]
async fn a_wrong_password_ends_nothing() {
    let server = FakeServer::start(|seen| match seen.target.as_str() {
        "/api/auth/signin" => (
            401,
            json!({"detail": "Wrong email or password"}).to_string(),
        ),
        _ => working(seen),
    })
    .await;
    let desk = desk();
    desk.engine.set_server(&server.url).await.unwrap();
    let answer = desk.engine.sign_in("asha@college.example", "x").await;
    assert!(matches!(answer, Err(Failure::Api { status: 401, .. })));
    assert_eq!(desk.engine.user().unwrap(), None);
}

#[tokio::test]
async fn signing_out_works_without_the_server() {
    let server = FakeServer::start(working).await;
    let desk = signed_in(&server).await;
    desk.engine.sync().await.unwrap();
    server.stop();
    desk.engine.sign_out().await.unwrap();
    assert_eq!(desk.engine.user().unwrap(), None);
    assert_eq!(desk.engine.copy().unwrap(), None);
    assert_eq!(desk.engine.vault.load(&server.url).await.unwrap(), None);
}

#[tokio::test]
async fn signing_out_ends_the_session_on_the_server() {
    let server = FakeServer::start(working).await;
    let desk = signed_in(&server).await;
    desk.engine.sign_out().await.unwrap();
    let last = server.seen().pop().unwrap();
    assert_eq!(last.target, "/api/auth/signout");
    assert_eq!(last.token(), Some("made-up-token"));
}

#[tokio::test]
async fn another_server_never_sees_the_old_token() {
    let first = FakeServer::start(working).await;
    let second = FakeServer::start(working).await;
    let desk = signed_in(&first).await;
    desk.engine.sync().await.unwrap();

    desk.engine.set_server(&first.url).await.unwrap();
    assert!(
        desk.engine.user().unwrap().is_some(),
        "the same server keeps the sign-in"
    );

    desk.engine.set_server(&second.url).await.unwrap();
    assert_eq!(desk.engine.user().unwrap(), None);
    assert_eq!(desk.engine.copy().unwrap(), None);
    let answer = desk.engine.request("GET", "/profile", &[], None).await;
    assert!(matches!(answer, Err(Failure::Api { status: 401, .. })));
    assert!(second.seen().iter().all(|seen| seen.token().is_none()));
    assert_eq!(first.seen().last().unwrap().target, "/api/auth/signout");
}

#[tokio::test]
async fn a_redirect_is_not_followed() {
    let other = FakeServer::start(working).await;
    let target = format!("{}/api/openings", other.url);
    let server = FakeServer::start(move |seen| match seen.target.as_str() {
        "/api/moved" => (307, target.clone()),
        _ => working(seen),
    })
    .await;
    let desk = signed_in(&server).await;
    let answer = desk.engine.request("GET", "/moved", &[], None).await;
    assert!(message(answer).contains("another address"));
    assert!(other.seen().is_empty());
}

#[tokio::test]
async fn errors_keep_their_meaning() {
    let server = FakeServer::start(|seen| match seen.target.as_str() {
        "/api/invalid" => (
            422,
            json!({"detail": [{"loc": ["body", "email"]}]}).to_string(),
        ),
        "/api/broken" => (500, "<html>oops</html>".to_owned()),
        "/api/down" => (503, String::new()),
        "/api/busy" => (
            503,
            json!({"detail": "No email could be sent."}).to_string(),
        ),
        "/api/odd" => (200, "<html>hello</html>".to_owned()),
        "/api/nothing" => (204, String::new()),
        _ => working(seen),
    })
    .await;
    let desk = signed_in(&server).await;
    let get = |path: &'static str| desk.engine.request("GET", path, &[], None);

    let invalid = Failure::Api {
        status: 422,
        body: json!({"detail": [{"loc": ["body", "email"]}]}),
    };
    assert_eq!(get("/invalid").await, Err(invalid.clone()));
    assert_eq!(
        serde_json::to_value(invalid).unwrap()["kind"],
        "api",
        "the screens tell errors apart by this word"
    );
    let broken = Failure::Api {
        status: 500,
        body: Value::Null,
    };
    assert_eq!(get("/broken").await, Err(broken));
    assert_eq!(get("/down").await, Err(Failure::Offline));
    let busy = get("/busy").await;
    assert!(matches!(busy, Err(Failure::Api { status: 503, .. })));
    assert!(message(get("/odd").await).contains("can't read"));
    assert_eq!(get("/nothing").await, Ok(Value::Null));
    assert!(
        desk.engine
            .request("TRACE", "/me", &[], None)
            .await
            .is_err()
    );
    server.stop();
    assert_eq!(get("/profile").await, Err(Failure::Offline));
    assert!(
        desk.engine.user().unwrap().is_some(),
        "being offline keeps the sign-in"
    );
}

#[tokio::test]
async fn sync_reads_every_page() {
    let server = FakeServer::start(working).await;
    let desk = signed_in(&server).await;
    let copy = desk.engine.sync().await.unwrap();
    assert_eq!(copy.openings.len(), 1100);
    assert_eq!(copy.applications.len(), 1);
    assert_eq!(desk.engine.copy().unwrap(), Some(copy));
    let first = &server.seen()[2].target;
    assert_eq!(first, "/api/openings?show_all=true&limit=500&offset=0");
}

#[tokio::test]
async fn a_failed_sync_keeps_the_last_copy() {
    let calls = std::sync::atomic::AtomicUsize::new(0);
    let server = FakeServer::start(move |seen| {
        let is_applications = seen.target == "/api/applications";
        if is_applications && calls.fetch_add(1, std::sync::atomic::Ordering::SeqCst) > 0 {
            return (500, String::new());
        }
        working(seen)
    })
    .await;
    let desk = signed_in(&server).await;
    let copy = desk.engine.sync().await.unwrap();
    assert!(desk.engine.sync().await.is_err());
    assert_eq!(desk.engine.copy().unwrap(), Some(copy));
}

#[tokio::test]
async fn an_answer_after_signing_out_is_not_saved() {
    let server = FakeServer::start(working).await;
    let desk = signed_in(&server).await;
    let number = desk.engine.session.lock().await.number;
    desk.engine.sign_out().await.unwrap();
    desk.engine.remember_user(&user(), number).await.unwrap();
    assert_eq!(desk.engine.user().unwrap(), None);

    // The same while a second person is already signed in.
    desk.engine
        .sign_in("asha@college.example", "x")
        .await
        .unwrap();
    desk.engine.end_session(&server.url, number).await.unwrap();
    assert!(desk.engine.user().unwrap().is_some());
}

#[tokio::test]
async fn the_saved_user_follows_changes() {
    let changed = json!({"id": "u1", "email": "asha@college.example", "role": "admin"});
    let answer = changed.to_string();
    let server = FakeServer::start(move |seen| match seen.target.as_str() {
        "/api/me" => (200, answer.clone()),
        _ => working(seen),
    })
    .await;
    let desk = signed_in(&server).await;
    desk.engine.request("GET", "/me", &[], None).await.unwrap();
    assert_eq!(desk.engine.user().unwrap(), Some(changed));
}

#[tokio::test]
async fn uploads_send_one_named_file() {
    let server = FakeServer::start(working).await;
    let desk = signed_in(&server).await;
    let fields = vec![("label".to_owned(), "Data roles".to_owned())];
    desk.engine
        .upload(
            "/resumes",
            "../cv.pdf",
            "application/pdf",
            b"%PDF made up".to_vec(),
            fields,
        )
        .await
        .unwrap();
    let sent = server.seen().pop().unwrap().body;
    assert!(sent.contains(r#"name="file"; filename="cv.pdf""#));
    assert!(sent.contains("application/pdf"));
    assert!(sent.contains("%PDF made up"));
    assert!(sent.contains(r#"name="label""#) && sent.contains("Data roles"));

    let before = server.seen().len();
    let huge = vec![0; LARGEST_UPLOAD + 1];
    let answer = desk
        .engine
        .upload("/resumes", "cv.pdf", "", huge, vec![])
        .await;
    assert!(message(answer).contains("too large"));
    assert_eq!(server.seen().len(), before, "nothing was sent");
}

#[tokio::test]
async fn only_documents_are_downloaded_to_open() {
    let server = FakeServer::start(working).await;
    let desk = signed_in(&server).await;
    let before = server.seen().len();
    let answer = desk.engine.download_to_open("/x", "run.sh", &[]).await;
    assert!(message(answer).contains("Save this one"));
    assert_eq!(server.seen().len(), before);
}

/// Looks at a real site, so it is started by hand.
#[tokio::test]
#[ignore = "needs a network"]
async fn https_works() {
    let engine = desk().engine;
    let answer = message(engine.set_server("https://pypi.org").await);
    assert!(answer.contains("isn't a server"), "{answer}");
}
