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

pub use rusqlite;
/// A Engine só entra no produto por este núcleo.
pub use vectora_engine as engine;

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
            user.clone().ok_or(IdentityError::Unavailable)?.join(rest)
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

/// Schema SQLite de produto, embutido da fonte única do repositório. O
/// arquivo continua sendo o contrato enquanto o Python existir; quem
/// aplica no boot passa a ser o Rust.
const PRODUCT_SCHEMA: &str =
    include_str!("../../../../backend/storage/migrations/sqlite/schema.sql");

fn schema_checksum() -> String {
    Sha256::digest(PRODUCT_SCHEMA.as_bytes())
        .iter()
        .map(|byte| format!("{byte:02x}"))
        .collect()
}

fn split_statements(sql: &str) -> Vec<String> {
    sql.lines()
        .filter(|line| !line.trim_start().starts_with("--"))
        .collect::<Vec<_>>()
        .join("\n")
        .split(';')
        .map(str::trim)
        .filter(|statement| !statement.is_empty())
        .map(str::to_owned)
        .collect()
}

fn alter_target(statement: &str) -> Option<(String, String)> {
    let words: Vec<&str> = statement.split_whitespace().collect();
    if words.len() >= 6
        && words[0].eq_ignore_ascii_case("ALTER")
        && words[1].eq_ignore_ascii_case("TABLE")
        && words[3].eq_ignore_ascii_case("ADD")
        && words[4].eq_ignore_ascii_case("COLUMN")
    {
        Some((
            words[2].trim_matches('"').to_owned(),
            words[5].trim_matches('"').to_owned(),
        ))
    } else {
        None
    }
}

/// Aplica o schema de produto em `data/backend.db` quando o checksum muda,
/// com a mesma semântica idempotente do runner anterior: controle de uma
/// linha, histórico de checksums e `ALTER ... ADD COLUMN` pulado quando a
/// coluna já existe. Retorna `true` se reaplicou.
pub fn apply_product_schema(home: &Path) -> Result<bool, IdentityError> {
    let data = home.join("data");
    fs::create_dir_all(&data).map_err(|_| IdentityError::Unavailable)?;
    let mut conn =
        Connection::open(data.join("backend.db")).map_err(|_| IdentityError::Unavailable)?;
    conn.busy_timeout(Duration::from_secs(30))
        .map_err(|_| IdentityError::Unavailable)?;
    conn.execute_batch(
        "PRAGMA journal_mode=WAL; PRAGMA synchronous=NORMAL; PRAGMA foreign_keys=ON;
         CREATE TABLE IF NOT EXISTS schema_migration_history (
             id INTEGER PRIMARY KEY AUTOINCREMENT, checksum TEXT NOT NULL,
             applied_at TEXT NOT NULL);
         CREATE TABLE IF NOT EXISTS schema_migrations (
             id INTEGER PRIMARY KEY CHECK (id = 1), checksum TEXT NOT NULL,
             applied_at TEXT NOT NULL);",
    )
    .map_err(|_| IdentityError::Unavailable)?;
    // Banco do sistema antigo de migrations não tem a coluna `id`: a tabela
    // é só bookkeeping, recria vazia e o schema idempotente reaplica tudo.
    let has_id: bool = conn
        .prepare("PRAGMA table_info(schema_migrations)")
        .and_then(|mut stmt| {
            let rows = stmt.query_map([], |row| row.get::<_, String>(1))?;
            Ok(rows.flatten().any(|name| name == "id"))
        })
        .map_err(|_| IdentityError::Unavailable)?;
    if !has_id {
        conn.execute_batch(
            "INSERT INTO schema_migration_history (checksum, applied_at)
             SELECT old.checksum, old.applied_at FROM schema_migrations old
             WHERE NOT EXISTS (SELECT 1 FROM schema_migration_history h
                 WHERE h.checksum = old.checksum AND h.applied_at = old.applied_at);
             DROP TABLE schema_migrations;
             CREATE TABLE schema_migrations (
                 id INTEGER PRIMARY KEY CHECK (id = 1), checksum TEXT NOT NULL,
                 applied_at TEXT NOT NULL);",
        )
        .map_err(|_| IdentityError::Unavailable)?;
    }
    let checksum = schema_checksum();
    let stored: Option<String> = conn
        .query_row(
            "SELECT checksum FROM schema_migrations WHERE id = 1",
            [],
            |row| row.get(0),
        )
        .optional()
        .map_err(|_| IdentityError::Unavailable)?;
    if stored.as_deref() == Some(checksum.as_str()) {
        return Ok(false);
    }
    let tx = conn.transaction().map_err(|_| IdentityError::Unavailable)?;
    for statement in split_statements(PRODUCT_SCHEMA) {
        if let Some((table, column)) = alter_target(&statement) {
            let exists: bool = tx
                .prepare(&format!("PRAGMA table_info({table})"))
                .and_then(|mut stmt| {
                    let rows = stmt.query_map([], |row| row.get::<_, String>(1))?;
                    Ok(rows.flatten().any(|name| name == column))
                })
                .map_err(|_| IdentityError::Unavailable)?;
            if exists {
                continue;
            }
        }
        tx.execute_batch(&statement)
            .map_err(|_| IdentityError::Unavailable)?;
    }
    let applied_at = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|elapsed| elapsed.as_secs().to_string())
        .unwrap_or_default();
    tx.execute(
        "INSERT INTO schema_migrations (id, checksum, applied_at) VALUES (1, ?1, ?2)
         ON CONFLICT(id) DO UPDATE SET checksum = ?1, applied_at = ?2",
        rusqlite::params![checksum, applied_at],
    )
    .map_err(|_| IdentityError::Unavailable)?;
    tx.execute(
        "INSERT INTO schema_migration_history (checksum, applied_at) VALUES (?1, ?2)",
        rusqlite::params![checksum, applied_at],
    )
    .map_err(|_| IdentityError::Unavailable)?;
    tx.commit().map_err(|_| IdentityError::Unavailable)?;
    Ok(true)
}

/// Destino de chat resolvido das configurações do produto: provider e
/// modelo ativos gravados pelo usuário, com a chave vinda do ambiente do
/// operador. Provider sem endpoint OpenAI-compatível conhecido não é
/// inventado — retorna `None` e o fluxo segue pela ponte.
#[derive(Clone, Debug, PartialEq, Eq)]
pub struct ProviderConfig {
    pub base_url: String,
    pub model: String,
    pub api_key: Option<String>,
}

pub fn provider_config(home: &Path) -> Option<ProviderConfig> {
    let conn = open_product_db(home, true).ok()?;
    let provider = app_setting(&conn, "active_provider")?
        .as_str()?
        .trim()
        .to_owned();
    let model = app_setting(&conn, "active_model")?
        .as_str()?
        .trim()
        .to_owned();
    if provider.is_empty() || model.is_empty() {
        return None;
    }
    let (base_url, key_env) = match provider.as_str() {
        "openai" => ("https://api.openai.com/v1", Some("OPENAI_API_KEY")),
        "openrouter" => ("https://openrouter.ai/api/v1", Some("OPENROUTER_API_KEY")),
        "ollama" => ("http://127.0.0.1:11434/v1", None),
        _ => return None,
    };
    let api_key = key_env
        .and_then(|name| env::var(name).ok())
        .filter(|key| !key.is_empty());
    if key_env.is_some() && api_key.is_none() {
        return None;
    }
    Some(ProviderConfig {
        base_url: base_url.to_owned(),
        model,
        api_key,
    })
}

/// Arquivos fixados de uma thread, persistidos no `extra` da sessão.
/// Thread inexistente ou extra inválido devolve lista vazia.
pub fn thread_pins(home: &Path, thread_id: &str) -> Vec<String> {
    let Ok(conn) = open_product_db(home, true) else {
        return Vec::new();
    };
    let extra: Option<String> = conn
        .query_row(
            "SELECT extra FROM vectora_sessions WHERE thread_id = ?1",
            [thread_id],
            |row| row.get(0),
        )
        .optional()
        .ok()
        .flatten();
    let Some(extra) = extra else {
        return Vec::new();
    };
    let Ok(value) = serde_json::from_str::<serde_json::Value>(&extra) else {
        return Vec::new();
    };
    value
        .get("pins")
        .and_then(|pins| pins.as_array())
        .map(|pins| {
            pins.iter()
                .filter_map(|pin| pin.as_str().map(str::to_owned))
                .collect()
        })
        .unwrap_or_default()
}

/// Grava os arquivos fixados mesclando com o `extra` existente e devolve a
/// lista normalizada persistida (trim, separador POSIX, sem duplicatas).
pub fn set_thread_pins(
    home: &Path,
    thread_id: &str,
    pins: &[String],
) -> Result<Vec<String>, IdentityError> {
    let mut clean: Vec<String> = Vec::new();
    for raw in pins {
        let path = raw.trim().replace('\\', "/");
        if !path.is_empty() && !clean.contains(&path) {
            clean.push(path);
        }
    }
    let conn = open_product_db(home, false)?;
    conn.execute_batch(
        "CREATE TABLE IF NOT EXISTS vectora_sessions (
             thread_id TEXT PRIMARY KEY, user_type TEXT NOT NULL DEFAULT 'human',
             created_at TEXT NOT NULL, last_activity TEXT NOT NULL,
             message_count INTEGER NOT NULL DEFAULT 0,
             extra TEXT NOT NULL DEFAULT '{}', mode TEXT NOT NULL DEFAULT 'code',
             pinned INTEGER NOT NULL DEFAULT 0);",
    )
    .map_err(|_| IdentityError::Unavailable)?;
    let existing: Option<String> = conn
        .query_row(
            "SELECT extra FROM vectora_sessions WHERE thread_id = ?1",
            [thread_id],
            |row| row.get(0),
        )
        .optional()
        .map_err(|_| IdentityError::Unavailable)?;
    let mut extra = existing
        .and_then(|raw| serde_json::from_str::<serde_json::Value>(&raw).ok())
        .filter(|value| value.is_object())
        .unwrap_or_else(|| serde_json::json!({}));
    extra["pins"] = serde_json::json!(clean);
    let now = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|elapsed| elapsed.as_secs().to_string())
        .unwrap_or_default();
    conn.execute(
        "INSERT INTO vectora_sessions
             (thread_id, created_at, last_activity, message_count, extra)
         VALUES (?1, ?2, ?2, 0, ?3)
         ON CONFLICT(thread_id) DO UPDATE SET
             last_activity = excluded.last_activity, extra = excluded.extra",
        rusqlite::params![thread_id, now, extra.to_string()],
    )
    .map_err(|_| IdentityError::Unavailable)?;
    Ok(clean)
}

/// Contagens de uso de tools do usuário na janela de 7 dias, lidas do
/// banco de produto. Sem tabela ou sem eventos, mapa vazio.
pub fn tool_usage_7d(home: &Path, user_id: &str) -> std::collections::BTreeMap<String, i64> {
    let mut counts = std::collections::BTreeMap::new();
    let Ok(conn) = Connection::open_with_flags(
        home.join("data/backend.db"),
        OpenFlags::SQLITE_OPEN_READ_ONLY,
    ) else {
        return counts;
    };
    let cutoff = SystemTime::now()
        .duration_since(UNIX_EPOCH)
        .map(|elapsed| elapsed.as_secs().saturating_sub(7 * 24 * 3600))
        .unwrap_or(0);
    // created_at é ISO-8601 UTC; comparar o prefixo de data basta pra janela.
    let Ok(mut stmt) = conn.prepare(
        "SELECT tool_name, COUNT(*) FROM tool_usage_events
         WHERE user_id = ?1 AND created_at >= datetime(?2, 'unixepoch')
         GROUP BY tool_name",
    ) else {
        return counts;
    };
    if let Ok(rows) = stmt.query_map(rusqlite::params![user_id, cutoff as i64], |row| {
        Ok((row.get::<_, String>(0)?, row.get::<_, i64>(1)?))
    }) {
        for (name, count) in rows.flatten() {
            counts.insert(name, count);
        }
    }
    counts
}

/// Workspaces registrados e o ativo do usuário, lidos de
/// `workspaces.json`. Acesso: root/admin veem todos; workspace sem dono
/// não é restringido; com dono, só o dono.
pub fn workspaces(
    home: &Path,
    user_id: &str,
    role: &str,
) -> (Vec<serde_json::Value>, Option<String>) {
    let Ok(raw) = fs::read_to_string(home.join("workspaces.json")) else {
        return (Vec::new(), None);
    };
    let Ok(data) = serde_json::from_str::<serde_json::Value>(&raw) else {
        return (Vec::new(), None);
    };
    let privileged = matches!(role, "root" | "admin");
    let list: Vec<serde_json::Value> = data
        .get("workspaces")
        .and_then(|items| items.as_array())
        .map(|items| {
            items
                .iter()
                .filter(|ws| {
                    privileged
                        || ws
                            .get("owner_id")
                            .and_then(|owner| owner.as_str())
                            .is_none_or(|owner| owner == user_id)
                })
                .map(|ws| {
                    serde_json::json!({
                        "id": ws.get("id").cloned().unwrap_or_default(),
                        "name": ws.get("name").cloned().unwrap_or_default(),
                        "cwd": ws.get("cwd").cloned().unwrap_or_default(),
                        "source_roots": ws.get("source_roots").cloned().unwrap_or_else(|| serde_json::json!([])),
                        "trusted": ws.get("trusted").cloned().unwrap_or_else(|| serde_json::json!(false)),
                        "hooks_approved": ws.get("hooks_approved").cloned().unwrap_or_else(|| serde_json::json!(false)),
                        "hooks_rules_pending": false,
                        "is_git_repo": ws.get("is_git_repo").cloned().unwrap_or_else(|| serde_json::json!(false)),
                        "git_remote": ws.get("git_remote").cloned().unwrap_or(serde_json::Value::Null),
                        "git_current_branch": ws.get("git_current_branch").cloned().unwrap_or(serde_json::Value::Null),
                        "git_default_branch": ws.get("git_default_branch").cloned().unwrap_or(serde_json::Value::Null),
                        "transport": ws.get("transport").cloned().unwrap_or_else(|| serde_json::json!("local")),
                        "remote_host": ws.get("remote_host").cloned().unwrap_or(serde_json::Value::Null),
                        "remote_path": ws.get("remote_path").cloned().unwrap_or(serde_json::Value::Null),
                        "codespace_name": ws.get("codespace_name").cloned().unwrap_or(serde_json::Value::Null),
                    })
                })
                .collect()
        })
        .unwrap_or_default();
    let active = data
        .get("active")
        .and_then(|active| active.get(user_id))
        .and_then(|id| id.as_str())
        .filter(|id| {
            list.iter()
                .any(|ws| ws.get("id").and_then(|value| value.as_str()) == Some(id))
        })
        .map(str::to_owned);
    (list, active)
}

fn app_setting(conn: &Connection, key: &str) -> Option<serde_json::Value> {
    let raw: Option<String> = conn
        .query_row(
            "SELECT value FROM app_settings WHERE key = ?1",
            [key],
            |row| row.get(0),
        )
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
    let header: JwtHeader = serde_json::from_slice(&URL_SAFE_NO_PAD.decode(header).ok()?).ok()?;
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
    let claims: JwtClaims = serde_json::from_slice(&URL_SAFE_NO_PAD.decode(payload).ok()?).ok()?;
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
            let role: Option<String> = conn.as_ref().and_then(|c| {
                c.query_row(
                    "SELECT role FROM users WHERE id = ?1",
                    [&claims.sub],
                    |row| row.get(0),
                )
                .optional()
                .ok()
                .flatten()
            });
            if let Some(role) =
                role.filter(|r| matches!(r.as_str(), "root" | "admin" | "member" | "viewer"))
            {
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
        let principal = principal(dir.path(), Some(&format!("Bearer {token}")), None).unwrap();
        assert_eq!(principal.id, "alice");
        assert_eq!(principal.role, "admin");
        let forged = sign(serde_json::json!({"sub":"alice","exp":exp}), "wrong-secret");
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
    fn product_schema_applies_once_and_is_idempotent() {
        let dir = tempfile::tempdir().unwrap();
        assert!(apply_product_schema(dir.path()).unwrap());
        assert!(!apply_product_schema(dir.path()).unwrap());
        let conn = Connection::open(dir.path().join("data/backend.db")).unwrap();
        let users: i64 = conn
            .query_row(
                "SELECT COUNT(*) FROM sqlite_master WHERE type='table' AND name='users'",
                [],
                |row| row.get(0),
            )
            .unwrap();
        assert_eq!(users, 1);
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
