//! Which addresses the app may talk to.

use url::{Host, Url};

use crate::failure::{Failure, Outcome};

/// Plain http to this computer is for development only. Release builds refuse it.
pub const ALLOW_LOCAL_HTTP: bool = cfg!(debug_assertions);

/// Turns what someone typed into an origin such as "https://tracker.example".
pub fn parse_server(typed: &str, allow_local_http: bool) -> Outcome<String> {
    let typed = typed.trim();
    if typed.is_empty() {
        return Err(Failure::local("Enter the server's address."));
    }
    let wrong =
        || Failure::local("That isn't a web address. It should look like https://tracker.example");
    if typed.contains(|c: char| c.is_whitespace() || c.is_control() || c == '\\') {
        return Err(wrong());
    }
    let full = if typed.contains("://") {
        typed.to_owned()
    } else {
        format!("https://{typed}")
    };
    let url = Url::parse(&full).map_err(|_| wrong())?;
    let host = url.host().ok_or_else(wrong)?;
    match url.scheme() {
        "https" => {}
        "http" if allow_local_http && is_this_computer(&host) => {}
        "http" => {
            return Err(Failure::local(
                "The app connects only over HTTPS. Use an address that starts with https://",
            ));
        }
        _ => return Err(wrong()),
    }
    // An empty name before the @ is dropped while parsing, so the text is checked too.
    if !url.username().is_empty() || url.password().is_some() || full.contains('@') {
        return Err(Failure::local(
            "Leave out the name and password. Enter only the server's address.",
        ));
    }
    if url.path() != "/" || url.query().is_some() || url.fragment().is_some() {
        return Err(Failure::local(
            "Enter only the server's address, without anything after its name.",
        ));
    }
    Ok(url.origin().ascii_serialization())
}

fn is_this_computer(host: &Host<&str>) -> bool {
    match host {
        Host::Domain(name) => *name == "localhost",
        Host::Ipv4(ip) => ip.octets() == [127, 0, 0, 1],
        Host::Ipv6(_) => false,
    }
}

/// The full address of an API call. It always stays on the saved server, under /api.
pub fn api_url(origin: &str, path: &str, query: &[(String, String)]) -> Outcome<Url> {
    let refused = || Failure::local("The app tried to open an address it isn't allowed to.");
    let bare = path.split('?').next().unwrap_or_default();
    let lower = bare.to_ascii_lowercase();
    let hidden = ["%2e", "%2f", "%5c"]
        .iter()
        .any(|code| lower.contains(code));
    let steps_out = bare.split('/').any(|part| part == "." || part == "..");
    if !path.starts_with('/')
        || bare.contains("//")
        || path.contains(|c: char| c == '\\' || c == '#' || c.is_control() || c.is_whitespace())
        || hidden
        || steps_out
    {
        return Err(refused());
    }
    let mut url = Url::parse(&format!("{origin}/api{path}")).map_err(|_| refused())?;
    if url.origin().ascii_serialization() != origin || !url.path().starts_with("/api/") {
        return Err(refused());
    }
    if !query.is_empty() {
        url.query_pairs_mut().extend_pairs(query);
    }
    Ok(url)
}

/// A link that may be handed to the user's browser.
pub fn web_link(link: &str) -> Outcome<String> {
    let link = link.trim();
    match Url::parse(link) {
        Ok(url)
            if matches!(url.scheme(), "http" | "https")
                && url.has_host()
                && !link.contains(char::is_control) =>
        {
            Ok(url.into())
        }
        _ => Err(Failure::local("That link can't be opened.")),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn message(outcome: Outcome<impl std::fmt::Debug>) -> String {
        match outcome.unwrap_err() {
            Failure::Local { message } => message,
            other => panic!("unexpected {other:?}"),
        }
    }

    #[test]
    fn accepts_a_host_with_or_without_https_and_slash() {
        for typed in [
            "tracker.example",
            " tracker.example/ ",
            "https://tracker.example",
            "https://tracker.example/",
            "HTTPS://Tracker.Example:443",
        ] {
            assert_eq!(
                parse_server(typed, false).unwrap(),
                "https://tracker.example"
            );
        }
        assert_eq!(
            parse_server("tracker.example:8443", false).unwrap(),
            "https://tracker.example:8443"
        );
    }

    #[test]
    fn plain_http_works_only_for_this_computer_in_development() {
        for typed in ["http://localhost:8106", "http://127.0.0.1:8106/"] {
            assert!(parse_server(typed, true).is_ok());
            assert!(message(parse_server(typed, false)).contains("HTTPS"));
        }
        for typed in [
            "http://tracker.example",
            "http://localhost.tracker.example",
            "http://127.0.0.2",
            "http://192.168.1.5",
        ] {
            assert!(message(parse_server(typed, true)).contains("HTTPS"));
        }
    }

    #[test]
    fn refuses_everything_that_is_more_than_an_address() {
        for typed in [
            "",
            "  ",
            "https://",
            "ftp://tracker.example",
            "file:///etc/passwd",
            "javascript://tracker.example",
            "tracker .example",
            "tracker.example\\@other.example",
            "https://asha@tracker.example",
            "https://asha:pw@tracker.example",
            "https://@tracker.example",
            "https://tracker.example/app",
            "https://tracker.example/?a=1",
            "https://tracker.example/#top",
            "https://tracker.example?",
        ] {
            assert!(parse_server(typed, true).is_err(), "{typed} was accepted");
        }
    }

    const HOME: &str = "https://tracker.example";

    #[test]
    fn api_calls_stay_on_the_server_under_api() {
        let query = [
            ("q".to_owned(), "R&D intern".to_owned()),
            ("type".to_owned(), "job".to_owned()),
            ("type".to_owned(), "internship".to_owned()),
        ];
        assert_eq!(
            api_url(HOME, "/openings", &query).unwrap().as_str(),
            "https://tracker.example/api/openings?q=R%26D+intern&type=job&type=internship"
        );
        assert_eq!(
            api_url(HOME, "/a/b?to=x%40y.example", &[])
                .unwrap()
                .as_str(),
            "https://tracker.example/api/a/b?to=x%40y.example"
        );
    }

    #[test]
    fn paths_that_try_to_leave_are_refused() {
        for path in [
            "",
            "openings",
            "@other.example/x",
            ".other.example/x",
            "https://other.example/",
            "//other.example/x",
            "/../admin",
            "/x/../../admin",
            "/./x",
            "/%2e%2e/admin",
            "/%2E%2E%2Fadmin",
            "/x%5c..",
            "/x\\..\\y",
            "/x#y",
            "/x\r\nHost: other.example",
            "/x y",
        ] {
            assert!(api_url(HOME, path, &[]).is_err(), "{path} was accepted");
        }
    }

    #[test]
    fn only_web_links_open() {
        assert_eq!(
            web_link(" https://jobs.example/1?a=b ").unwrap(),
            "https://jobs.example/1?a=b"
        );
        assert!(web_link("http://jobs.example").is_ok());
        for link in [
            "",
            "jobs.example",
            "file:///etc/passwd",
            "javascript:alert(1)",
            "mailto:a@b.example",
            "smb://x.example/y",
            "--help",
        ] {
            assert!(web_link(link).is_err(), "{link} was accepted");
        }
    }
}
