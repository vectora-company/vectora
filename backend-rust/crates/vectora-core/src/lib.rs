//! Núcleo Rust do produto: único dono da Engine, dos caminhos, do SQLite
//! compartilhado, da escrita atômica e da identidade local.
//!
//! Settings e os próximos domínios consomem este crate. O host HTTP não
//! depende da Engine diretamente e não abre SQLite por conta própria.

use std::{
    env, fs,
    io::Write,
    path::{Path, PathBuf},
    time::{Duration, SystemTime, UNIX_EPOCH},
};

use base64::{Engine as _, engine::general_purpose::URL_SAFE_NO_PAD};
use rusqlite::{Connection, OpenFlags, OptionalExtension};
use serde::Deserialize;
use sha2::{Digest, Sha256};

/// A Engine só entra no produto por este núcleo.
pub use vectora_engine as engine;
pub use rusqlite;

pub mod registry;
pub use registry::{Capability, ModuleDescriptor, Owner, Registry, RegistryError};

#[derive(Clone, Debug, PartialEq, Eq)]
pub struct Principal {
    pub id: String,
    pub role: String,
}

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum IdentityError {
    Unauthorized,
    Forbidden,
    Unavailable,
}

pub fn user_home() -> Result<PathBuf, IdentityError> {
    env::var_os(if cfg!(windows) { "USERPROFILE" } else { "HOME" })
        .map(PathBuf::from)
        .ok_or(IdentityError::Unavailable)
}

/// Resolve a home do produto com a mesma precedência do backend Python:
/// `VECTORA_HOME`, depois `VECTORA_RUNTIME_PROFILE`, depois `.vectora`.
pub fn product_home() -> Result<PathBuf, IdentityError> {
    let user = user_home().ok();
    if let Some(path) = env::var_os("VECTORA_HOME").filter(|p| !p.is_empty()) {
        let raw = path.to_string_lossy();
        let path = if raw == "~" {
            user.clone().ok_or(IdentityError::Unavailable)?
        } else if let Some(rest) = raw.strip_prefix("~/").or_else(|| raw.strip_prefix("~\\")) {
            user.clone()
                .ok_or(IdentityError::Unavailable)?
                .join(rest)
        } else {
            PathBuf::from(path)
        };
        return if path.is_absolute() {
            Ok(path)
        } else {
            user.map(|u| u.join(path)).ok_or(IdentityError::Unavailable)
        };
    }
    let profile: String = env::var("VECTORA_RUNTIME_PROFILE")
        .unwrap_or_default()
        .trim()
        .chars()
        .map(|c| {
            if c.is_ascii_alphanumeric() || c == '-' || c == '_' {
                c
            } else {
                '-'
            }
        })
        .collect();
    let directory = match profile.as_str() {
        "" | "stable" => ".vectora".to_owned(),
        "dev" => ".vectora-dev".to_owned(),
        _ => format!(".vectora-{profile}"),
    };
    user.map(|u| u.join(directory))
        .ok_or(IdentityError::Unavailable)
}

pub fn writable_directory(path: &Path) -> bool {
    if !path.is_dir() {
        return false;
    }
    #[cfg(unix)]
    {
        use std::os::unix::ffi::OsStrExt;
        let Ok(path) = std::ffi::CString::new(path.as_os_str().as_bytes()) else {
            return false;
        };
        // SAFETY: a string terminada em NUL permanece válida durante access.
        unsafe { libc::access(path.as_ptr(), libc::W_OK | libc::X_OK) == 0 }
    }
    #[cfg(not(unix))]
    {
        fs::metadata(path).is_ok_and(|m| !m.permissions().readonly())
    }
}

/// Abre o SQLite de produto com os pragmas uniformes do núcleo.
/// O arquivo continua compartilhado com o Python remanescente durante a
/// transição; quem abre, abre por aqui.
pub fn open_product_db(home: &Path, read_only: bool) -> Result<Connection, IdentityError> {
    let flags = if read_only {
        OpenFlags::SQLITE_OPEN_READ_ONLY
    } else {
        OpenFlags::SQLITE_OPEN_READ_WRITE | OpenFlags::SQLITE_OPEN_CREATE
    };
    let conn = Connection::open_with_flags(home.join("checkpoints.db"), flags)
        .map_err(|_| IdentityError::Unavailable)?;
    conn.busy_timeout(Duration::from_secs(30))
        .map_err(|_| IdentityError::Unavailable)?;
    if !read_only {
        conn.execute_batch(
            "PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL; PRAGMA foreign_keys=ON;",
        )
        .map_err(|_| IdentityError::Unavailable)?;
    }
    Ok(conn)
}

/// Ledger da Engine em arquivo dedicado, nunca compartilhado com o schema
/// de produto. É aqui que storage, conversas e loop nativos vão morar.
pub fn open_engine_ledger(
    home: &Path,
) -> Result<engine::storage::sqlite::SqliteLedger, IdentityError> {
    fs::create_dir_all(home).map_err(|_| IdentityError::Unavailable)?;
    engine::storage::sqlite::SqliteLedger::open_persistent(home.join("engine.db"))
        .map_err(|_| IdentityError::Unavailable)
}

/// Escrita atômica com fsync do arquivo e do diretório.
pub fn write_atomic(path: &Path, bytes: &[u8]) -> Result<(), IdentityError> {
    let dir = path.parent().ok_or(IdentityError::Unavailable)?;
    let mut tmp = tempfile::NamedTempFile::new_in(dir).map_err(|_| IdentityError::Unavailable)?;
    tmp.write_all(bytes)
        .map_err(|_| IdentityError::Unavailable)?;
    tmp.as_file()
        .sync_all()
        .map_err(|_| IdentityError::Unavailable)?;
    tmp.persist(path).map_err(|_| IdentityError::Unavailable)?;
    #[cfg(unix)]
    fs::File::open(dir)
        .and_then(|f| f.sync_all())
        .map_err(|_| IdentityError::Unavailable)?;
    Ok(())
}

fn app_setting(conn: &Connection, key: &str) -> Option<serde_json::Value> {
    let raw: Option<String> = conn
        .query_row("SELECT value FROM app_settings WHERE key = ?1", [key], |row| {
            row.get(0)
        })
        .optional()
        .ok()?;
    raw.and_then(|v| serde_json::from_str(&v).ok())
}

fn auth_required(conn: Option<&Connection>) -> bool {
    if let Ok(raw) = env::var("VECTORA_AUTH_REQUIRED") {
        return !matches!(raw.to_lowercase().as_str(), "false" | "0" | "no");
    }
    conn.and_then(|c| app_setting(c, "auth_required"))
        .and_then(|v| v.as_bool())
        .unwrap_or(true)
}

#[derive(Deserialize)]
struct JwtHeader {
    alg: String,
}

#[derive(Deserialize)]
struct JwtClaims {
    sub: String,
    exp: i64,
}

fn hmac_sha256(key: &[u8], message: &[u8]) -> [u8; 32] {
    let mut block = [0u8; 64];
    if key.len() > 64 {
        block[..32].copy_from_slice(&Sha256::digest(key));
    } else {
        block[..key.len()].copy_from_slice(key);
    }
    let inner: Vec<u8> = block.iter().map(|b| b ^ 0x36).collect();
    let outer: Vec<u8> = block.iter().map(|b| b ^ 0x5c).collect();
    let mut hasher = Sha256::new();
    hasher.update(&inner);
    hasher.update(message);
    let inner_hash = hasher.finalize();
    let mut hasher = Sha256::new();
    hasher.update(&outer);
    hasher.update(inner_hash);
    hasher.finalize().into()
}

fn constant_time_eq(a: &[u8], b: &[u8]) -> bool {
    if a.len() != b.len() {
        return false;
    }
    a.iter().zip(b).fold(0u8, |acc, (x, y)| acc | (x ^ y)) == 0
}

fn verify_access_token(token: &str, secret: &str) -> Option<JwtClaims> {
    let mut parts = token.split('.');
    let (header, payload, signature) = (parts.next()?, parts.next()?, parts.next()?);
    if parts.next().is_some() {
        return None;
    }
    let header: JwtHeader =
        serde_json::from_slice(&URL_SAFE_NO_PAD.decode(header).ok()?).ok()?;
    if header.alg != "HS256" {
        return None;
    }
    let expected = hmac_sha256(
        secret.as_bytes(),
        format!("{header}.{payload}", header = token.split('.').next()?).as_bytes(),
    );
    let given = URL_SAFE_NO_PAD.decode(signature).ok()?;
    if !constant_time_eq(&expected, &given) {
        return None;
    }
    let claims: JwtClaims =
        serde_json::from_slice(&URL_SAFE_NO_PAD.decode(payload).ok()?).ok()?;
    let now = SystemTime::now().duration_since(UNIX_EPOCH).ok()?.as_secs() as i64;
    if claims.exp <= now || claims.sub.is_empty() {
        return None;
    }
    Some(claims)
}

fn token_from_headers(authorization: Option<&str>, cookie: Option<&str>) -> Option<String> {
    if let Some(value) = authorization
        && let Some(token) = value.strip_prefix("Bearer ")
    {
        return Some(token.trim().to_owned());
    }
    cookie.and_then(|raw| {
        raw.split(';').find_map(|part| {
            part.trim()
                .strip_prefix("vectora_access=")
                .map(str::to_owned)
        })
    })
}

/// Identidade nativa: valida o JWT HS256 com a mesma `auth.key`, confere o
/// usuário e a role atuais no SQLite e reproduz o usuário local virtual
/// quando a autenticação está desligada. Token de serviço continua proibido
/// nas rotas administrativas nativas, como antes.
pub fn principal(
    home: &Path,
    authorization: Option<&str>,
    cookie: Option<&str>,
) -> Result<Principal, IdentityError> {
    let token = token_from_headers(authorization, cookie);
    if token.as_deref().is_some_and(|t| t.starts_with("vst_")) {
        return Err(IdentityError::Forbidden);
    }
    let conn = open_product_db(home, true).ok();
    if let Some(token) = token.as_deref().filter(|t| !t.is_empty()) {
        let secret = fs::read_to_string(home.join("auth.key"))
            .map(|s| s.trim().to_owned())
            .map_err(|_| IdentityError::Unauthorized)?;
        if let Some(claims) = verify_access_token(token, &secret) {
            let role: Option<String> = conn
                .as_ref()
                .and_then(|c| {
                    c.query_row("SELECT role FROM users WHERE id = ?1", [&claims.sub], |row| {
                        row.get(0)
                    })
                    .optional()
                    .ok()
                    .flatten()
                });
            if let Some(role) = role.filter(|r| {
                matches!(r.as_str(), "root" | "admin" | "member" | "viewer")
            }) {
                return Ok(Principal {
                    id: claims.sub,
                    role,
                });
            }
        }
    }
    if !auth_required(conn.as_ref()) {
        return Ok(Principal {
            id: "local".into(),
            role: "root".into(),
        });
    }
    Err(IdentityError::Unauthorized)
}

#[cfg(test)]
mod tests {
    use super::*;

    fn sign(payload: serde_json::Value, secret: &str) -> String {
        let header = URL_SAFE_NO_PAD.encode(br#"{"alg":"HS256","typ":"JWT"}"#);
        let payload = URL_SAFE_NO_PAD.encode(payload.to_string());
        let signature = URL_SAFE_NO_PAD.encode(hmac_sha256(
            secret.as_bytes(),
            format!("{header}.{payload}").as_bytes(),
        ));
        format!("{header}.{payload}.{signature}")
    }

    fn home_with_user() -> tempfile::TempDir {
        let dir = tempfile::tempdir().unwrap();
        fs::write(dir.path().join("auth.key"), "test-secret").unwrap();
        let conn = Connection::open(dir.path().join("checkpoints.db")).unwrap();
        conn.execute_batch(
            "CREATE TABLE app_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL);
             CREATE TABLE users (id TEXT PRIMARY KEY, role TEXT NOT NULL);
             INSERT INTO users VALUES ('alice', 'admin');",
        )
        .unwrap();
        dir
    }

    #[test]
    fn native_identity_verifies_jwt_and_current_role() {
        let dir = home_with_user();
        let exp = SystemTime::now()
            .duration_since(UNIX_EPOCH)
            .unwrap()
            .as_secs() as i64
            + 600;
        let token = sign(
            serde_json::json!({"sub":"alice","role":"viewer","exp":exp}),
            "test-secret",
        );
        let principal = principal(
            dir.path(),
            Some(&format!("Bearer {token}")),
            None,
        )
        .unwrap();
        assert_eq!(principal.id, "alice");
        assert_eq!(principal.role, "admin");
        let forged = sign(
            serde_json::json!({"sub":"alice","exp":exp}),
            "wrong-secret",
        );
        assert_eq!(
            principal(dir.path(), Some(&format!("Bearer {forged}")), None),
            Err(IdentityError::Unauthorized)
        );
        assert_eq!(
            principal(dir.path(), Some("Bearer vst_service"), None),
            Err(IdentityError::Forbidden)
        );
    }

    #[test]
    fn local_mode_and_engine_ledger_are_native() {
        let dir = home_with_user();
        let conn = Connection::open(dir.path().join("checkpoints.db")).unwrap();
        conn.execute(
            "INSERT INTO app_settings VALUES ('auth_required','false','now')",
            [],
        )
        .unwrap();
        drop(conn);
        assert_eq!(principal(dir.path(), None, None).unwrap().role, "root");
        let ledger = open_engine_ledger(dir.path()).unwrap();
        drop(ledger);
        assert!(dir.path().join("engine.db").is_file());
        write_atomic(&dir.path().join("state.json"), b"{}").unwrap();
        assert_eq!(
            fs::read_to_string(dir.path().join("state.json")).unwrap(),
            "{}"
        );
    }
}
