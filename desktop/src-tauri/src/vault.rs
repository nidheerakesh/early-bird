//! The sign-in token, kept in the system keyring.

use std::fmt;

/// A token that cannot end up in a log by accident.
#[derive(Clone, PartialEq)]
pub struct Token(String);

impl Token {
    pub fn new(text: String) -> Self {
        Self(text)
    }

    pub fn reveal(&self) -> &str {
        &self.0
    }
}

impl fmt::Debug for Token {
    fn fmt(&self, f: &mut fmt::Formatter) -> fmt::Result {
        f.write_str("Token(hidden)")
    }
}

/// There is no keyring, it is locked, or the user refused.
#[derive(Debug, PartialEq)]
pub struct Unavailable;

pub enum Vault {
    /// The keyring of the desktop. The text is the app's identifier.
    System(String),
    #[cfg(test)]
    Fake(std::sync::Mutex<std::collections::HashMap<String, Token>>),
    #[cfg(test)]
    Missing,
}

impl Vault {
    pub async fn save(&self, server: &str, token: &Token) -> Result<(), Unavailable> {
        match self {
            Self::System(app) => system::save(app, server, token).await,
            #[cfg(test)]
            Self::Fake(all) => {
                all.lock().unwrap().insert(server.into(), token.clone());
                Ok(())
            }
            #[cfg(test)]
            Self::Missing => Err(Unavailable),
        }
    }

    pub async fn load(&self, server: &str) -> Result<Option<Token>, Unavailable> {
        match self {
            Self::System(app) => system::load(app, server).await,
            #[cfg(test)]
            Self::Fake(all) => Ok(all.lock().unwrap().get(server).cloned()),
            #[cfg(test)]
            Self::Missing => Err(Unavailable),
        }
    }

    pub async fn delete(&self, server: &str) -> Result<(), Unavailable> {
        match self {
            Self::System(app) => system::delete(app, server).await,
            #[cfg(test)]
            Self::Fake(all) => {
                all.lock().unwrap().remove(server);
                Ok(())
            }
            #[cfg(test)]
            Self::Missing => Err(Unavailable),
        }
    }
}

#[cfg(target_os = "linux")]
mod system {
    use std::collections::HashMap;

    use secret_service::{EncryptionType, Error, SecretService};

    use super::{Token, Unavailable};

    impl From<Error> for Unavailable {
        fn from(_: Error) -> Self {
            Unavailable
        }
    }

    fn labels<'a>(app: &'a str, server: &'a str) -> HashMap<&'a str, &'a str> {
        HashMap::from([("application", app), ("server", server)])
    }

    async fn connect() -> Result<SecretService<'static>, Error> {
        // The token crosses the session bus encrypted.
        SecretService::connect(EncryptionType::Dh).await
    }

    pub async fn save(app: &str, server: &str, token: &Token) -> Result<(), Unavailable> {
        let service = connect().await?;
        let keyring = match service.get_default_collection().await {
            Err(Error::NoResult) => {
                service
                    .create_collection("Default keyring", "default")
                    .await?
            }
            other => other?,
        };
        keyring.ensure_unlocked().await?;
        let label = format!("Sign-in for {server}");
        let secret = token.reveal().as_bytes();
        keyring
            .create_item(&label, labels(app, server), secret, true, "text/plain")
            .await?;
        Ok(())
    }

    pub async fn load(app: &str, server: &str) -> Result<Option<Token>, Unavailable> {
        let service = connect().await?;
        let found = service.search_items(labels(app, server)).await?;
        let item = match (found.unlocked.first(), found.locked.first()) {
            (Some(item), _) => item,
            (None, Some(item)) => {
                item.unlock().await?;
                item
            }
            (None, None) => return Ok(None),
        };
        let secret = item.get_secret().await?;
        Ok(String::from_utf8(secret).ok().map(Token::new))
    }

    pub async fn delete(app: &str, server: &str) -> Result<(), Unavailable> {
        let service = connect().await?;
        let found = service.search_items(labels(app, server)).await?;
        for item in found.unlocked.iter().chain(&found.locked) {
            item.ensure_unlocked().await?;
            item.delete().await?;
        }
        Ok(())
    }
}

/// Other systems come later. Until then the sign-in lasts as long as the app runs.
#[cfg(not(target_os = "linux"))]
mod system {
    use super::{Token, Unavailable};

    pub async fn save(_: &str, _: &str, _: &Token) -> Result<(), Unavailable> {
        Err(Unavailable)
    }
    pub async fn load(_: &str, _: &str) -> Result<Option<Token>, Unavailable> {
        Err(Unavailable)
    }
    pub async fn delete(_: &str, _: &str) -> Result<(), Unavailable> {
        Err(Unavailable)
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn a_token_never_prints() {
        let token = Token::new("made-up-token".into());
        assert!(!format!("{token:?}").contains("made-up"));
    }

    /// Needs a running keyring, so it is started by hand:
    /// `dbus-run-session -- sh -c 'printf x | gnome-keyring-daemon --unlock --components=secrets
    /// && cargo test -- --ignored'`
    #[tokio::test]
    #[ignore = "needs a system keyring"]
    async fn the_system_keyring_keeps_one_token_per_server() {
        let vault = Vault::System("example.test.app".into());
        let (a, b) = ("https://a.example", "https://b.example");
        vault.delete(a).await.unwrap();
        assert_eq!(vault.load(a).await.unwrap(), None);
        vault.save(a, &Token::new("one".into())).await.unwrap();
        vault.save(a, &Token::new("two".into())).await.unwrap();
        vault.save(b, &Token::new("three".into())).await.unwrap();
        assert_eq!(vault.load(a).await.unwrap(), Some(Token::new("two".into())));
        vault.delete(a).await.unwrap();
        assert_eq!(vault.load(a).await.unwrap(), None);
        assert_eq!(
            vault.load(b).await.unwrap(),
            Some(Token::new("three".into()))
        );
        vault.delete(b).await.unwrap();
    }
}
