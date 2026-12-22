//! Product settings share the existing SQLite records with the compatibility backend.
use std::{env, fs, path::PathBuf, time::Duration};

use axum::{
    Json,
    body::to_bytes,
    extract::Request,
    http::{HeaderMap, StatusCode, header},
    response::{IntoResponse, Response},
};
use chrono::Utc;
use fs2::FileExt;
use rusqlite::{Connection, OptionalExtension, TransactionBehavior, params};
use serde::Deserialize;
use serde_json::{Map, Value, json};

use crate::Host;

const PREFS: &[&str] = &[
    "selectedModel",
    "timezone",
    "theme",
    "language",
    "chatMode",
    "permissionMode",
    "reasoningEffort",
    "decisionModelsEnabled",
    "decisionModelProvider",
    "decisionModelSurfaces",
    "transcriptionMode",
    "sidebarPosition",
    "autoUpdateEnabled",
    "weeklyInsightEnabled",
    "weeklyInsightWeeks",
    "weeklyInsightDismissedWindow",
];
const DECISIONS: &[&str] = &[
    "decisionModelsEnabled",
    "decisionModelProvider",
    "decisionModelSurfaces",
];
const LIMITS: &[(&str, &str, i64, i64, i64)] = &[
    ("pdf_pages", "media_pdf_max_pages", 20, 1, 500),
    ("video_frames", "media_video_max_frames", 12, 1, 300),
    ("max_side", "media_image_max_side", 1280, 256, 4096),
    ("quality", "media_image_quality", 80, 30, 95),
    ("max_images", "media_max_images", 60, 8, 500),
];
const MEDIA_MODELS: &[&str] = &[
    "ollama_image_model",
    "ollama_tts_model",
    "ollama_video_model",
    "openrouter_image_model",
    "openrouter_tts_model",
    "openrouter_video_model",
];

#[derive(Deserialize)]
pub(crate) struct Principal {
    pub(crate) id: String,
    pub(crate) role: String,
}

pub(crate) const CAPABILITIES: &[&str] = &[
    "settings.preferences.read",
    "settings.preferences.write",
    "settings.timezone",
    "settings.rag",
    "settings.media_limits",
    "settings.media_models",
    "settings.transcription",
    "settings.image_fallback",
    "settings.server.read",
    "settings.server.write",
    "settings.safe_roots",
    "settings.storage.preferences",
];

pub(crate) fn configured(id: &str) -> bool {
    let Ok(home) = home() else {
        return false;
    };
    if !writable_directory(&home) {
        return false;
    }
    if id == "settings.safe_roots" || id.starts_with("settings.server.") {
        return true;
    }
    Connection::open_with_flags(
        home.join("checkpoints.db"),
        if id == "settings.preferences.read" {
            rusqlite::OpenFlags::SQLITE_OPEN_READ_ONLY
        } else {
            rusqlite::OpenFlags::SQLITE_OPEN_READ_WRITE
        },
    )
    .and_then(|conn| {
        conn.query_row("SELECT 1 FROM app_settings LIMIT 1", [], |_| Ok(()))
            .optional()
    })
    .is_ok()
}

fn writable_directory(path: &std::path::Path) -> bool {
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

pub(crate) fn home() -> Result<PathBuf, StatusCode> {
    let user = env::var_os(if cfg!(windows) { "USERPROFILE" } else { "HOME" }).map(PathBuf::from);
    if let Some(path) = env::var_os("VECTORA_HOME").filter(|p| !p.is_empty()) {
        let raw = path.to_string_lossy();
        let path = if raw == "~" {
            user.clone().ok_or(StatusCode::SERVICE_UNAVAILABLE)?
        } else if let Some(rest) = raw.strip_prefix("~/").or_else(|| raw.strip_prefix("~\\")) {
            user.clone()
                .ok_or(StatusCode::SERVICE_UNAVAILABLE)?
                .join(rest)
        } else {
            PathBuf::from(path)
        };
        return if path.is_absolute() {
            Ok(path)
        } else {
            user.map(|u| u.join(path))
                .ok_or(StatusCode::SERVICE_UNAVAILABLE)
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
        _ if profile
            .chars()
            .all(|c| c.is_ascii_alphanumeric() || c == '-' || c == '_') =>
        {
            format!(".vectora-{profile}")
        }
        _ => ".vectora".to_owned(),
    };
    user.map(|u| u.join(directory))
        .ok_or(StatusCode::SERVICE_UNAVAILABLE)
}

fn read(conn: &Connection, key: &str) -> Result<Value, StatusCode> {
    let raw: Option<String> = conn
        .query_row(
            "SELECT value FROM app_settings WHERE key = ?1",
            [key],
            |row| row.get(0),
        )
        .optional()
        .map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?;
    raw.map(|v| serde_json::from_str(&v).map_err(|_| StatusCode::SERVICE_UNAVAILABLE))
        .unwrap_or(Ok(Value::Null))
}

fn write(conn: &Connection, key: &str, value: &Value) -> Result<(), StatusCode> {
    conn.execute(
        "INSERT INTO app_settings (key,value,updated_at) VALUES (?1,?2,?3) ON CONFLICT(key) DO UPDATE SET value=excluded.value,updated_at=excluded.updated_at",
        params![key, value.to_string(), Utc::now().to_rfc3339()],
    ).map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?;
    Ok(())
}

fn valid_pref(key: &str, value: &Value) -> bool {
    match key {
        "chatMode" | "decisionModelsEnabled" | "autoUpdateEnabled" | "weeklyInsightEnabled" => {
            value.is_boolean()
        }
        "weeklyInsightWeeks" => matches!(value.as_i64(), Some(1 | 2 | 4)),
        "decisionModelProvider" => value.as_str().is_some_and(|s| {
            matches!(
                s,
                "clef-local" | "laya-local" | "clef-api" | "jev-api" | "openrouter-api"
            )
        }),
        "decisionModelSurfaces" => value.as_object().is_some_and(|m| {
            m.iter().all(|(k, v)| {
                matches!(
                    k.as_str(),
                    "hitl"
                        | "subagents"
                        | "plan_mode"
                        | "kanban"
                        | "browser"
                        | "mcp"
                        | "terminal"
                        | "network"
                        | "background"
                        | "connectors"
                ) && v.is_boolean()
            })
        }),
        "transcriptionMode" => value
            .as_str()
            .is_some_and(|s| matches!(s, "local" | "remote")),
        "theme" => value
            .as_str()
            .is_some_and(|s| matches!(s, "dark" | "light" | "system")),
        "language" => value
            .as_str()
            .is_some_and(|s| matches!(s, "en" | "es" | "pt" | "pt-BR")),
        "permissionMode" => value
            .as_str()
            .is_some_and(|s| matches!(s, "ask" | "accept_edits" | "plan" | "auto" | "bypass")),
        "reasoningEffort" => value
            .as_str()
            .is_some_and(|s| matches!(s, "low" | "medium" | "high" | "max")),
        "sidebarPosition" => value
            .as_str()
            .is_some_and(|s| matches!(s, "left" | "right")),
        _ => value.as_str().is_some_and(|s| s.len() <= 4096),
    }
}

fn object(value: Value) -> Result<Map<String, Value>, StatusCode> {
    match value {
        Value::Null => Ok(Map::new()),
        Value::Object(m) => Ok(m),
        _ => Err(StatusCode::SERVICE_UNAVAILABLE),
    }
}

fn prefs_view(
    all: &Map<String, Value>,
    user: &str,
    workspace: Option<&str>,
) -> Result<Value, StatusCode> {
    let mut prefs = object(all.get(user).cloned().unwrap_or(Value::Null))?;
    let scoped = prefs.remove("decision_model_workspace_prefs");
    prefs.remove("_decision_model_revision");
    if let Some(id) = workspace
        && let Some(values) = scoped
            .as_ref()
            .and_then(|v| v.get(id))
            .and_then(Value::as_object)
    {
        prefs.extend(
            values
                .iter()
                .filter(|(k, _)| k.as_str() != "_decision_model_revision")
                .map(|(k, v)| (k.clone(), v.clone())),
        );
    }
    Ok(Value::Object(prefs))
}

fn bump(map: &mut Map<String, Value>) {
    let revision = map
        .get("_decision_model_revision")
        .and_then(Value::as_u64)
        .unwrap_or(0);
    map.insert(
        "_decision_model_revision".into(),
        json!(revision.saturating_add(1)),
    );
}

fn update_prefs(
    conn: &Connection,
    user: &str,
    workspace: Option<&str>,
    changes: &Map<String, Value>,
) -> Result<Value, StatusCode> {
    if !changes
        .iter()
        .all(|(k, v)| PREFS.contains(&k.as_str()) && valid_pref(k, v))
    {
        return Err(StatusCode::UNPROCESSABLE_ENTITY);
    }
    let mut all = object(read(conn, "frontend_prefs")?)?;
    let mut prefs = object(all.remove(user).unwrap_or(Value::Null))?;
    let mut scoped_changes = Map::new();
    let mut changed = false;
    for (key, value) in changes {
        if workspace.is_some() && DECISIONS.contains(&key.as_str()) {
            scoped_changes.insert(key.clone(), value.clone());
        } else {
            changed |= DECISIONS.contains(&key.as_str()) && prefs.get(key) != Some(value);
            prefs.insert(key.clone(), value.clone());
        }
    }
    if changed {
        bump(&mut prefs);
    }
    if let Some(id) = workspace.filter(|_| !scoped_changes.is_empty()) {
        let mut workspaces = object(
            prefs
                .remove("decision_model_workspace_prefs")
                .unwrap_or(Value::Null),
        )?;
        let mut scoped = object(workspaces.remove(id).unwrap_or(Value::Null))?;
        if scoped_changes.iter().any(|(k, v)| scoped.get(k) != Some(v)) {
            bump(&mut scoped);
        }
        scoped.extend(scoped_changes);
        workspaces.insert(id.into(), Value::Object(scoped));
        prefs.insert(
            "decision_model_workspace_prefs".into(),
            Value::Object(workspaces),
        );
    }
    all.insert(user.into(), Value::Object(prefs));
    write(conn, "frontend_prefs", &Value::Object(all.clone()))?;
    prefs_view(&all, user, workspace)
}

fn update_map(
    conn: &Connection,
    key: &str,
    changes: &Map<String, Value>,
    allowed: &[&str],
) -> Result<Map<String, Value>, StatusCode> {
    if !changes.keys().all(|k| allowed.contains(&k.as_str())) {
        return Err(StatusCode::UNPROCESSABLE_ENTITY);
    }
    let mut data = object(read(conn, key)?)?;
    data.extend(
        changes
            .iter()
            .filter(|(_, v)| !v.is_null())
            .map(|(k, v)| (k.clone(), v.clone())),
    );
    write(conn, key, &Value::Object(data.clone()))?;
    Ok(data)
}

fn server_config(home: PathBuf, changes: Option<&Map<String, Value>>) -> Result<Value, StatusCode> {
    fs::create_dir_all(&home).map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?;
    let path = home.join("config.toml");
    let lock = fs::OpenOptions::new()
        .read(true)
        .write(true)
        .create(true)
        .truncate(false)
        .open(home.join("config.toml.lock"))
        .map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?;
    lock.lock_exclusive()
        .map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?;
    let source = match fs::read_to_string(&path) {
        Ok(s) => s,
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => String::new(),
        Err(_) => return Err(StatusCode::SERVICE_UNAVAILABLE),
    };
    let mut doc = source
        .parse::<toml_edit::DocumentMut>()
        .map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?;
    if let Some(changes) = changes {
        for (key, value) in changes {
            let valid = match key.as_str() {
                "default_model" => value.as_str().is_some_and(|s| s.len() <= 4096),
                "max_recursion" => value.as_i64().is_some_and(|n| n > 0),
                "allow_public_signup" => value.is_boolean(),
                _ => false,
            };
            if !value.is_null() && !valid
                || !matches!(
                    key.as_str(),
                    "default_model" | "max_recursion" | "allow_public_signup"
                )
            {
                return Err(StatusCode::UNPROCESSABLE_ENTITY);
            }
        }
        if !doc.contains_key("server") {
            doc["server"] = toml_edit::Item::Table(toml_edit::Table::new());
        }
        let table = doc["server"]
            .as_table_like_mut()
            .ok_or(StatusCode::SERVICE_UNAVAILABLE)?;
        for (key, value) in changes.iter().filter(|(_, v)| !v.is_null()) {
            let item = match value {
                Value::String(s) => toml_edit::value(s.as_str()),
                Value::Number(_) => toml_edit::value(value.as_i64().unwrap()),
                Value::Bool(b) => toml_edit::value(*b),
                _ => unreachable!(),
            };
            table.insert(key, item);
        }
        use std::io::Write;
        let mut tmp =
            tempfile::NamedTempFile::new_in(&home).map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?;
        tmp.write_all(doc.to_string().as_bytes())
            .map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?;
        tmp.as_file()
            .sync_all()
            .map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?;
        tmp.persist(&path)
            .map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?;
        #[cfg(unix)]
        fs::File::open(&home)
            .and_then(|f| f.sync_all())
            .map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?;
    }
    let mut result = Map::new();
    if let Some(table) = doc.get("server").and_then(|v| v.as_table_like()) {
        for key in ["default_model", "max_recursion", "allow_public_signup"] {
            if let Some(value) = table.get(key) {
                let value = if let Some(v) = value.as_str() {
                    json!(v)
                } else if let Some(v) = value.as_integer() {
                    json!(v)
                } else if let Some(v) = value.as_bool() {
                    json!(v)
                } else {
                    return Err(StatusCode::SERVICE_UNAVAILABLE);
                };
                result.insert(key.into(), value);
            }
        }
    }
    Ok(Value::Object(result))
}

// A ponte fornece metadados de capacidades e gerencia credenciais de licença.
async fn upstream(
    host: &Host,
    headers: &HeaderMap,
    method: &str,
    path: &str,
    body: Option<&Value>,
) -> Result<Value, StatusCode> {
    let mut req = axum::http::Request::builder()
        .method(method)
        .uri(format!("http://{}{path}", host.upstream));
    if let Some(token) = &host.bridge_token {
        req = req.header("x-vectora-rust-bridge", token.as_ref());
    }
    for name in [header::AUTHORIZATION, header::COOKIE] {
        if let Some(value) = headers.get(&name) {
            req = req.header(name, value);
        }
    }
    if body.is_some() {
        req = req.header(header::CONTENT_TYPE, "application/json");
    }
    let req = req
        .body(axum::body::Body::from(
            body.map(Value::to_string).unwrap_or_default(),
        ))
        .map_err(|_| StatusCode::BAD_REQUEST)?;
    let response = tokio::time::timeout(Duration::from_secs(15), host.client.request(req))
        .await
        .map_err(|_| StatusCode::BAD_GATEWAY)?
        .map_err(|_| StatusCode::BAD_GATEWAY)?;
    if !response.status().is_success() {
        return Err(response.status());
    }
    use http_body_util::BodyExt;
    let bytes = http_body_util::Limited::new(response.into_body(), 1024 * 1024)
        .collect()
        .await
        .map_err(|_| StatusCode::BAD_GATEWAY)?
        .to_bytes();
    serde_json::from_slice(&bytes).map_err(|_| StatusCode::BAD_GATEWAY)
}

fn execute(
    path: &str,
    method: &str,
    user: &str,
    workspace: Option<&str>,
    body: Value,
    home: PathBuf,
) -> Result<Value, StatusCode> {
    let mut conn = Connection::open(home.join("checkpoints.db"))
        .map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?;
    conn.busy_timeout(Duration::from_secs(30))
        .map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?;
    let tx = conn
        .transaction_with_behavior(TransactionBehavior::Immediate)
        .map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?;
    tx.execute_batch("CREATE TABLE IF NOT EXISTS vectora_settings_schema (singleton INTEGER PRIMARY KEY CHECK(singleton=1), version INTEGER NOT NULL); INSERT OR IGNORE INTO vectora_settings_schema(singleton,version) VALUES (1,1);").map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?;
    let version: i64 = tx
        .query_row(
            "SELECT version FROM vectora_settings_schema WHERE singleton=1",
            [],
            |r| r.get(0),
        )
        .map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?;
    if version != 1 {
        return Err(StatusCode::SERVICE_UNAVAILABLE);
    }
    let changes = match body {
        Value::Object(m) => m,
        Value::Null => Map::new(),
        _ => return Err(StatusCode::UNPROCESSABLE_ENTITY),
    };
    let patch = method == "PATCH";
    let result = match path {
        "/settings/prefs" => {
            if patch {
                update_prefs(&tx, user, workspace, &changes)?
            } else {
                prefs_view(&object(read(&tx, "frontend_prefs")?)?, user, workspace)?
            }
        }
        "/settings/flags" => {
            let required = match env::var("VECTORA_AUTH_REQUIRED") {
                Ok(v) => !matches!(v.to_lowercase().as_str(), "false" | "0" | "no"),
                Err(_) => read(&tx, "auth_required")?.as_bool().unwrap_or(true),
            };
            json!({"enable_features_beta":true,"auth_required":required,"local_configured":read(&tx,"local_user_name")?.as_str().is_some_and(|s| !s.is_empty())})
        }
        "/admin/timezone" => {
            if patch {
                let zone = match changes.get("timezone") {
                    Some(v) => v.as_str().ok_or(StatusCode::UNPROCESSABLE_ENTITY)?,
                    None => "",
                }
                .trim();
                if changes.keys().any(|k| k != "timezone")
                    || (!zone.is_empty() && zone.parse::<chrono_tz::Tz>().is_err())
                {
                    return Err(StatusCode::UNPROCESSABLE_ENTITY);
                }
                write(&tx, "user_timezone", &json!(zone))?;
            }
            let zone = read(&tx, "user_timezone")?
                .as_str()
                .unwrap_or("")
                .to_owned();
            if patch {
                json!({"status":"updated","timezone":zone})
            } else {
                json!({"timezone":zone,"available":chrono_tz::TZ_VARIANTS.iter().map(|tz| tz.name()).collect::<Vec<_>>()})
            }
        }
        "/rag/settings" => {
            let allowed = [
                "reranker_enabled",
                "reranker_top_k",
                "rerank_model",
                "embed_model",
                "ingest_file_types",
            ];
            if patch
                && changes.iter().any(|(k, v)| {
                    !v.is_null()
                        && match k.as_str() {
                            "reranker_enabled" => !v.is_boolean(),
                            "reranker_top_k" => !v.as_i64().is_some_and(|n| n > 0),
                            "rerank_model" | "embed_model" => !v.is_string(),
                            "ingest_file_types" => {
                                !v.as_array().is_some_and(|a| a.iter().all(Value::is_string))
                            }
                            _ => true,
                        }
                })
            {
                return Err(StatusCode::UNPROCESSABLE_ENTITY);
            }
            let data = if patch {
                update_map(&tx, "rag_settings", &changes, &allowed)?
            } else {
                object(read(&tx, "rag_settings")?)?
            };
            let mut result = json!({"reranker_enabled":true,"reranker_top_k":5,"rerank_model":"","embed_model":"","ingest_file_types":[]});
            result.as_object_mut().unwrap().extend(data);
            result
        }
        "/admin/media-limits" => {
            let mut updates = Map::new();
            if patch {
                for (key, value) in &changes {
                    let Some((_, stored, _, min, max)) =
                        LIMITS.iter().find(|(k, _, _, _, _)| *k == key)
                    else {
                        return Err(StatusCode::UNPROCESSABLE_ENTITY);
                    };
                    if value.is_null() {
                        continue;
                    }
                    let n = value
                        .as_i64()
                        .filter(|n| n >= min && n <= max)
                        .ok_or(StatusCode::UNPROCESSABLE_ENTITY)?;
                    updates.insert((*stored).into(), json!(n.to_string()));
                }
                for (key, value) in updates {
                    write(&tx, &key, &value)?;
                }
            }
            let mut result = Map::new();
            for (name, key, default, min, max) in LIMITS {
                let val = read(&tx, key)?;
                let n = val
                    .as_i64()
                    .or_else(|| val.as_str().and_then(|s| s.parse().ok()))
                    .unwrap_or(*default)
                    .clamp(*min, *max);
                result.insert(
                    (*name).into(),
                    json!({"value":n,"default":default,"min":min,"max":max}),
                );
            }
            Value::Object(result)
        }
        "/admin/media-models" => {
            if patch && changes.values().any(|v| !v.is_null() && !v.is_string()) {
                return Err(StatusCode::UNPROCESSABLE_ENTITY);
            }
            let data = if patch {
                update_map(&tx, "media_settings", &changes, MEDIA_MODELS)?
            } else {
                object(read(&tx, "media_settings")?)?
            };
            let models: Map<String, Value> = MEDIA_MODELS
                .iter()
                .map(|key| {
                    let value = data
                        .get(*key)
                        .and_then(Value::as_str)
                        .filter(|s| !s.trim().is_empty())
                        .map(str::to_owned)
                        .unwrap_or_else(|| env::var(key.to_uppercase()).unwrap_or_default());
                    ((*key).into(), json!(value.trim()))
                })
                .collect();
            if patch {
                json!({"status":"updated","models":models})
            } else {
                json!({"models":models})
            }
        }
        _ => return Err(StatusCode::NOT_FOUND),
    };
    tx.commit().map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?;
    Ok(result)
}

fn validate_transcription(body: &Value) -> Result<Map<String, Value>, StatusCode> {
    let changes = body.as_object().ok_or(StatusCode::UNPROCESSABLE_ENTITY)?;
    let mut result = Map::new();
    for (key, value) in changes {
        let stored = match key.as_str() {
            "model" => "stt_local_model",
            "language" => "stt_language",
            "system_command" => "stt_system_command",
            "system_model" => "stt_system_model",
            _ => return Err(StatusCode::UNPROCESSABLE_ENTITY),
        };
        if value.is_null() {
            continue;
        }
        let value = value
            .as_str()
            .ok_or(StatusCode::UNPROCESSABLE_ENTITY)?
            .trim();
        match key.as_str() {
            "model" if !matches!(value, "tiny" | "base" | "small" | "medium" | "large-v3") => {
                return Err(StatusCode::UNPROCESSABLE_ENTITY);
            }
            "language" if !value.is_empty() => {
                let parts: Vec<_> = value.split(['-', '_']).collect();
                if parts.len() > 2
                    || !(2..=3).contains(&parts[0].len())
                    || !parts[0].bytes().all(|b| b.is_ascii_lowercase())
                    || (parts.len() == 2
                        && (!(2..=4).contains(&parts[1].len())
                            || !parts[1].bytes().all(|b| b.is_ascii_alphabetic())))
                {
                    return Err(StatusCode::UNPROCESSABLE_ENTITY);
                }
            }
            "system_model" if !value.is_empty() => {
                let path = if let Some(rest) = value.strip_prefix("~/") {
                    env::var_os(if cfg!(windows) { "USERPROFILE" } else { "HOME" })
                        .map(PathBuf::from)
                        .ok_or(StatusCode::UNPROCESSABLE_ENTITY)?
                        .join(rest)
                } else {
                    PathBuf::from(value)
                };
                if !path.is_file()
                    || !path
                        .extension()
                        .is_some_and(|s| s.eq_ignore_ascii_case("bin"))
                {
                    return Err(StatusCode::UNPROCESSABLE_ENTITY);
                }
            }
            "system_command" if !value.is_empty() => {
                let path = if let Some(rest) = value.strip_prefix("~/") {
                    env::var_os(if cfg!(windows) { "USERPROFILE" } else { "HOME" })
                        .map(PathBuf::from)
                        .ok_or(StatusCode::UNPROCESSABLE_ENTITY)?
                        .join(rest)
                } else {
                    PathBuf::from(value)
                };
                let candidates = if path.components().count() > 1 || path.is_absolute() {
                    vec![path]
                } else {
                    env::var_os("PATH")
                        .map(|p| env::split_paths(&p).map(|dir| dir.join(&path)).collect())
                        .unwrap_or_default()
                };
                if !candidates.iter().any(|p| {
                    p.is_file()
                        && p.file_name().is_some_and(|n| {
                            n.to_string_lossy().to_lowercase().starts_with("whisper")
                        })
                        && executable(p)
                }) {
                    return Err(StatusCode::UNPROCESSABLE_ENTITY);
                }
            }
            _ => {}
        }
        result.insert(stored.into(), json!(value));
    }
    Ok(result)
}

fn executable(path: &std::path::Path) -> bool {
    #[cfg(unix)]
    {
        use std::os::unix::fs::PermissionsExt;
        path.metadata()
            .is_ok_and(|m| m.permissions().mode() & 0o111 != 0)
    }
    #[cfg(not(unix))]
    {
        path.is_file()
    }
}

pub fn handles(path: &str, method: &str) -> bool {
    matches!(
        (path, method),
        ("/settings/flags", "GET")
            | (
                "/settings/prefs"
                    | "/admin/config"
                    | "/admin/storage"
                    | "/admin/transcription"
                    | "/admin/model/image-fallback"
                    | "/admin/timezone"
                    | "/rag/settings"
                    | "/admin/media-limits"
                    | "/admin/media-models",
                "GET" | "PATCH"
            )
    )
}

pub(crate) async fn identity(host: &Host, headers: &HeaderMap) -> Result<Principal, StatusCode> {
    if headers
        .get(header::AUTHORIZATION)
        .and_then(|v| v.to_str().ok())
        .is_some_and(|v| v.starts_with("Bearer vst_"))
    {
        return Err(StatusCode::FORBIDDEN);
    }
    let mut req = axum::http::Request::builder()
        .method("GET")
        .uri(format!("http://{}/auth/me", host.upstream));
    if let Some(token) = &host.bridge_token {
        req = req.header("x-vectora-rust-bridge", token.as_ref());
    }
    for name in [header::AUTHORIZATION, header::COOKIE] {
        if let Some(value) = headers.get(&name) {
            req = req.header(name, value);
        }
    }
    let req = req
        .body(axum::body::Body::empty())
        .map_err(|_| StatusCode::BAD_REQUEST)?;
    let response = tokio::time::timeout(Duration::from_secs(10), host.client.request(req))
        .await
        .map_err(|_| StatusCode::BAD_GATEWAY)?
        .map_err(|_| StatusCode::BAD_GATEWAY)?;
    if !response.status().is_success() {
        return Err(StatusCode::UNAUTHORIZED);
    }
    let bytes = http_body_util::Limited::new(response.into_body(), 65536);
    use http_body_util::BodyExt;
    let bytes = bytes
        .collect()
        .await
        .map_err(|_| StatusCode::BAD_GATEWAY)?
        .to_bytes();
    let principal: Principal =
        serde_json::from_slice(&bytes).map_err(|_| StatusCode::BAD_GATEWAY)?;
    if principal.id.starts_with("service:") {
        return Err(StatusCode::FORBIDDEN);
    }
    Ok(principal)
}

async fn run(host: Host, request: Request) -> Result<Value, StatusCode> {
    let path = request.uri().path().to_owned();
    let method = request.method().as_str().to_owned();
    let query_workspace = request
        .uri()
        .query()
        .and_then(|q| q.split('&').find_map(|p| p.strip_prefix("workspace_id=")))
        .map(str::to_owned);
    let headers = request.headers().clone();
    let bytes = to_bytes(request.into_body(), 1024 * 1024)
        .await
        .map_err(|_| StatusCode::PAYLOAD_TOO_LARGE)?;
    let mut body: Value = if method == "PATCH" {
        serde_json::from_slice(&bytes).map_err(|_| StatusCode::UNPROCESSABLE_ENTITY)?
    } else {
        Value::Null
    };
    let workspace = if path == "/settings/prefs" && method == "PATCH" {
        match body
            .as_object_mut()
            .ok_or(StatusCode::UNPROCESSABLE_ENTITY)?
            .remove("workspace_id")
        {
            Some(Value::String(id)) => Some(id),
            Some(Value::Null) | None => None,
            _ => return Err(StatusCode::UNPROCESSABLE_ENTITY),
        }
    } else if path == "/settings/prefs" {
        query_workspace
    } else {
        None
    };
    if workspace.as_ref().is_some_and(|s| {
        s.is_empty()
            || !s
                .chars()
                .all(|c| c.is_ascii_alphanumeric() || c == '-' || c == '_')
    }) {
        return Err(StatusCode::UNPROCESSABLE_ENTITY);
    }
    let user = if path == "/settings/flags" {
        String::new()
    } else {
        let principal = identity(&host, &headers).await?;
        if path.starts_with("/admin/") && !matches!(principal.role.as_str(), "admin" | "root") {
            return Err(StatusCode::FORBIDDEN);
        }
        if path == "/admin/config" && method == "PATCH" && principal.role != "root" {
            return Err(StatusCode::FORBIDDEN);
        }
        if let Some(id) = workspace.as_ref().filter(|_| path == "/settings/prefs") {
            // Reuse the product's workspace ownership check until auth is native.
            let mut req = axum::http::Request::builder()
                .method("GET")
                .uri(format!("http://{}/workspaces/{id}/hooks", host.upstream));
            if let Some(token) = &host.bridge_token {
                req = req.header("x-vectora-rust-bridge", token.as_ref());
            }
            for name in [header::AUTHORIZATION, header::COOKIE] {
                if let Some(value) = headers.get(&name) {
                    req = req.header(name, value);
                }
            }
            let response = tokio::time::timeout(
                Duration::from_secs(10),
                host.client.request(
                    req.body(axum::body::Body::empty())
                        .map_err(|_| StatusCode::BAD_REQUEST)?,
                ),
            )
            .await
            .map_err(|_| StatusCode::BAD_GATEWAY)?
            .map_err(|_| StatusCode::BAD_GATEWAY)?;
            if !response.status().is_success() {
                return Err(StatusCode::from_u16(response.status().as_u16())
                    .unwrap_or(StatusCode::FORBIDDEN));
            }
        }
        principal.id
    };
    let home = home()?;
    if path == "/admin/storage" {
        if method == "GET" {
            // A sondagem de saúde pertence aos backends de armazenamento.
            return upstream(&host, &headers, "GET", &path, None).await;
        }
        let changes = body.as_object().ok_or(StatusCode::UNPROCESSABLE_ENTITY)?;
        if changes.keys().any(|k| {
            matches!(
                k.as_str(),
                "postgres_dsn" | "redis_url" | "qdrant_url" | "qdrant_api_key"
            )
        }) {
            return upstream(&host, &headers, "PATCH", &path, Some(&body)).await;
        }
        if changes
            .keys()
            .any(|k| !matches!(k.as_str(), "storage_mode" | "services"))
        {
            return Err(StatusCode::UNPROCESSABLE_ENTITY);
        }
        if changes
            .get("storage_mode")
            .is_some_and(|v| !matches!(v.as_str(), Some("lite" | "complete")))
        {
            return Err(StatusCode::UNPROCESSABLE_ENTITY);
        }
        if let Some(services) = changes.get("services") {
            for (name, config) in services
                .as_object()
                .ok_or(StatusCode::UNPROCESSABLE_ENTITY)?
            {
                let config = config.as_object().ok_or(StatusCode::UNPROCESSABLE_ENTITY)?;
                if !matches!(name.as_str(), "postgres" | "redis" | "qdrant")
                    || config
                        .keys()
                        .any(|k| !matches!(k.as_str(), "self_hosted" | "start_command"))
                    || config.get("self_hosted").is_some_and(|v| !v.is_boolean())
                    || config
                        .get("start_command")
                        .is_some_and(|v| !v.is_null() && !v.is_string())
                {
                    return Err(StatusCode::UNPROCESSABLE_ENTITY);
                }
            }
        }
        let changes = changes.clone();
        tokio::task::spawn_blocking(move || {
            let mut conn = Connection::open(home.join("checkpoints.db")).map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?;
            conn.busy_timeout(Duration::from_secs(30)).map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?;
            let tx = conn.transaction_with_behavior(TransactionBehavior::Immediate).map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?;
            if let Some(mode) = changes.get("storage_mode") { write(&tx, "storage_mode", mode)?; }
            if let Some(services) = changes.get("services").and_then(Value::as_object) {
                let mut saved = object(read(&tx, "storage_services")?)?;
                for (name, config) in services {
                    let command = config.get("start_command").and_then(Value::as_str).filter(|s| !s.is_empty());
                    saved.insert(name.clone(), json!({"self_hosted":config.get("self_hosted").and_then(Value::as_bool).unwrap_or(false),"start_command":command}));
                }
                write(&tx, "storage_services", &Value::Object(saved))?;
            }
            tx.commit().map_err(|_| StatusCode::SERVICE_UNAVAILABLE)
        }).await.map_err(|_| StatusCode::SERVICE_UNAVAILABLE)??;
        let mut result = json!({"status":"updated"});
        if let Some(mode) = body.get("storage_mode") {
            result["storage_mode"] = mode.clone();
        }
        if let Some(services) = body.get("services").and_then(Value::as_object) {
            result["services"] = json!(services.keys().collect::<Vec<_>>());
        }
        return Ok(result);
    }
    if path == "/admin/transcription" {
        if method == "PATCH" {
            let changes = validate_transcription(&body)?;
            // As chaves individuais são compartilhadas com o serviço de transcrição.
            let home = home.clone();
            tokio::task::spawn_blocking(move || {
                let mut conn = Connection::open(home.join("checkpoints.db"))
                    .map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?;
                conn.busy_timeout(Duration::from_secs(30))
                    .map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?;
                let tx = conn
                    .transaction_with_behavior(TransactionBehavior::Immediate)
                    .map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?;
                for (key, value) in changes {
                    write(&tx, &key, &value)?;
                }
                tx.commit().map_err(|_| StatusCode::SERVICE_UNAVAILABLE)
            })
            .await
            .map_err(|_| StatusCode::SERVICE_UNAVAILABLE)??;
        }
        return upstream(&host, &headers, "GET", &path, None).await;
    }
    if path == "/admin/model/image-fallback" {
        if method == "GET" {
            let value = tokio::task::spawn_blocking(move || {
                let conn = Connection::open(home.join("checkpoints.db"))
                    .map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?;
                read(&conn, "image_fallback_model")
            })
            .await
            .map_err(|_| StatusCode::SERVICE_UNAVAILABLE)??;
            return Ok(json!({"model": value.as_str().unwrap_or("")}));
        }
        let obj = body.as_object().ok_or(StatusCode::UNPROCESSABLE_ENTITY)?;
        if obj.keys().any(|key| key != "model") {
            return Err(StatusCode::UNPROCESSABLE_ENTITY);
        }
        let model = obj
            .get("model")
            .map(|v| v.as_str().ok_or(StatusCode::UNPROCESSABLE_ENTITY))
            .transpose()?
            .unwrap_or("")
            .trim()
            .to_owned();
        upstream(
            &host,
            &headers,
            "POST",
            "/admin/model/image-fallback/validate",
            Some(&json!({"model":model})),
        )
        .await?;
        tokio::task::spawn_blocking(move || {
            let conn = Connection::open(home.join("checkpoints.db"))
                .map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?;
            write(&conn, "image_fallback_model", &json!(model))
        })
        .await
        .map_err(|_| StatusCode::SERVICE_UNAVAILABLE)??;
        return Ok(
            json!({"status":"updated","model":body.get("model").and_then(Value::as_str).unwrap_or("").trim()}),
        );
    }
    if path == "/admin/config" {
        if method == "GET" {
            let mut base = upstream(&host, &headers, "GET", &path, None).await?;
            let overrides = tokio::task::spawn_blocking(move || server_config(home, None))
                .await
                .map_err(|_| StatusCode::SERVICE_UNAVAILABLE)??;
            base.as_object_mut().ok_or(StatusCode::BAD_GATEWAY)?.extend(
                overrides
                    .as_object()
                    .ok_or(StatusCode::SERVICE_UNAVAILABLE)?
                    .clone(),
            );
            return Ok(base);
        }
        let changes = body.as_object().ok_or(StatusCode::UNPROCESSABLE_ENTITY)?;
        if changes.contains_key("vectora_token") {
            // A licença mantém seu fluxo próprio, incluindo invalidação de cache no serviço Python.
            return upstream(&host, &headers, "PATCH", &path, Some(&body)).await;
        }
        let changes = changes.clone();
        tokio::task::spawn_blocking(move || server_config(home, Some(&changes)))
            .await
            .map_err(|_| StatusCode::SERVICE_UNAVAILABLE)??;
        let updated: Vec<_> = body
            .as_object()
            .unwrap()
            .iter()
            .filter(|(_, v)| !v.is_null())
            .map(|(k, _)| k)
            .collect();
        return Ok(json!({"status":"updated","updated":updated}));
    }
    tokio::task::spawn_blocking(move || {
        execute(&path, &method, &user, workspace.as_deref(), body, home)
    })
    .await
    .map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?
}

pub async fn handle(host: Host, request: Request) -> Response {
    match run(host, request).await {
        Ok(value) => Json(value).into_response(),
        Err(status) => (
            status,
            Json(json!({"detail":status.canonical_reason().unwrap_or("Settings error")})),
        )
            .into_response(),
    }
}

fn portable_config(conn: &Connection, user: &str) -> Result<Value, StatusCode> {
    let prefs = prefs_view(&object(read(conn, "frontend_prefs")?)?, user, None)?;
    let mut result = Map::new();
    for key in ["theme", "language", "selectedModel", "sidebarPosition"] {
        if let Some(value) = prefs
            .get(key)
            .filter(|v| !v.is_null() && v.as_str() != Some(""))
        {
            result.insert(key.into(), value.clone());
        }
    }
    if let Some(zone) = read(conn, "user_timezone")?
        .as_str()
        .filter(|s| !s.is_empty())
    {
        result.insert("timezone".into(), json!(zone));
    }
    let payload = Value::Object(result);
    // O mesmo schema do envelope valida também os valores já persistidos.
    vectora_transfer::export(vectora_transfer::Kind::Config, &payload, None, "validation")
        .map_err(|_| StatusCode::UNPROCESSABLE_ENTITY)?;
    Ok(payload)
}

fn apply_portable_config(
    home: PathBuf,
    user: &str,
    payload: &Value,
    selected: &[String],
) -> Result<Value, StatusCode> {
    let fields = payload
        .as_object()
        .ok_or(StatusCode::UNPROCESSABLE_ENTITY)?;
    let mut changes = Map::new();
    let mut zone = None;
    let mut seen = std::collections::HashSet::new();
    for key in selected {
        let value = fields
            .get(key)
            .filter(|v| !v.is_null())
            .ok_or(StatusCode::UNPROCESSABLE_ENTITY)?;
        if !seen.insert(key) {
            return Err(StatusCode::UNPROCESSABLE_ENTITY);
        }
        if key == "timezone" {
            let value = value
                .as_str()
                .filter(|s| s.parse::<chrono_tz::Tz>().is_ok())
                .ok_or(StatusCode::UNPROCESSABLE_ENTITY)?;
            zone = Some(value.to_owned());
        } else {
            changes.insert(key.clone(), value.clone());
        }
    }
    let mut conn = Connection::open(home.join("checkpoints.db"))
        .map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?;
    conn.busy_timeout(Duration::from_secs(30))
        .map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?;
    let tx = conn
        .transaction_with_behavior(TransactionBehavior::Immediate)
        .map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?;
    update_prefs(&tx, user, None, &changes)?;
    if let Some(zone) = zone {
        write(&tx, "user_timezone", &json!(zone))?;
    }
    let result = portable_config(&tx, user)?;
    tx.commit().map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?;
    Ok(result)
}

async fn transfer_config_inner(
    host: Host,
    request: Request,
    operation: &str,
) -> Result<Value, StatusCode> {
    use base64::{Engine as _, engine::general_purpose::STANDARD};
    use vectora_transfer::Kind;
    let principal = identity(&host, request.headers()).await?;
    let bytes = to_bytes(request.into_body(), 45 * 1024 * 1024)
        .await
        .map_err(|_| StatusCode::PAYLOAD_TOO_LARGE)?;
    let body: Value =
        serde_json::from_slice(&bytes).map_err(|_| StatusCode::UNPROCESSABLE_ENTITY)?;
    let password = body
        .get("password")
        .and_then(Value::as_str)
        .map(str::to_owned);
    if password.as_ref().is_some_and(|s| s.len() > 1024) {
        return Err(StatusCode::UNPROCESSABLE_ENTITY);
    }
    let home = home()?;
    let user = principal.id;
    let operation = operation.to_owned();
    let admin = matches!(principal.role.as_str(), "admin" | "root");
    tokio::task::spawn_blocking(move || {
        if operation == "export" {
            let conn = Connection::open(home.join("checkpoints.db")).map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?;
            let payload = portable_config(&conn, &user)?;
            let file = vectora_transfer::export(Kind::Config, &payload, password.as_deref(), env!("VECTORA_PRODUCT_VERSION"))
                .map_err(|_| StatusCode::UNPROCESSABLE_ENTITY)?;
            return Ok(json!({"file":STANDARD.encode(file)}));
        }
        let file = body.get("file").and_then(Value::as_str).and_then(|s| STANDARD.decode(s).ok())
            .ok_or(StatusCode::UNPROCESSABLE_ENTITY)?;
        let payload = vectora_transfer::inspect(&file, Kind::Config, password.as_deref())
            .map_err(|_| StatusCode::UNPROCESSABLE_ENTITY)?;
        if operation == "inspect" {
            let conn = Connection::open(home.join("checkpoints.db")).map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?;
            let current = portable_config(&conn, &user)?;
            let count = payload.as_object().map_or(0, Map::len);
            return Ok(json!({"payload":payload,"count":count,"current":current,"can_apply_timezone":admin}));
        }
        let selected: Vec<String> = serde_json::from_value(body.get("selected").cloned().unwrap_or(json!([])))
            .map_err(|_| StatusCode::UNPROCESSABLE_ENTITY)?;
        if selected.iter().any(|k| k == "timezone") && !admin { return Err(StatusCode::FORBIDDEN); }
        let result = apply_portable_config(home, &user, &payload, &selected)?;
        Ok(json!({"config":result}))
    }).await.map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?
}

pub async fn transfer_config(host: Host, request: Request, operation: &str) -> Response {
    match transfer_config_inner(host, request, operation).await {
        Ok(value) => Json(value).into_response(),
        Err(status) => (
            status,
            Json(json!({"detail":status.canonical_reason().unwrap_or("Transfer error")})),
        )
            .into_response(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    fn database() -> tempfile::TempDir {
        let dir = tempfile::tempdir().unwrap();
        let conn = Connection::open(dir.path().join("checkpoints.db")).unwrap();
        conn.execute_batch("CREATE TABLE app_settings (key TEXT PRIMARY KEY,value TEXT NOT NULL,updated_at TEXT NOT NULL)").unwrap();
        dir
    }

    #[test]
    fn server_configuration_preserves_license_and_rejects_invalid_updates() {
        let dir = tempfile::tempdir().unwrap();
        let file = dir.path().join("config.toml");
        fs::write(
            &file,
            "[license]\ntoken = \"sentinel\"\n[server]\nmax_recursion = 50\n",
        )
        .unwrap();
        let changes = json!({"default_model":"provider:model","max_recursion":64});
        server_config(dir.path().into(), changes.as_object()).unwrap();
        let source = fs::read_to_string(&file).unwrap();
        assert!(source.contains("sentinel"));
        assert_eq!(
            server_config(dir.path().into(), None).unwrap()["max_recursion"],
            64
        );
        let invalid = json!({"allow_public_signup":true,"max_recursion":-1});
        assert!(server_config(dir.path().into(), invalid.as_object()).is_err());
        assert_eq!(fs::read_to_string(file).unwrap(), source);
    }

    #[test]
    fn transcription_rejects_invalid_fields_and_languages() {
        assert!(validate_transcription(&json!({"model":"large-v3","language":"pt-BR"})).is_ok());
        for invalid in [
            json!({"model":"unknown"}),
            json!({"language":"../../"}),
            json!({"token":"secret"}),
        ] {
            assert!(validate_transcription(&invalid).is_err());
        }
    }

    #[test]
    fn migrates_without_losing_existing_values_and_rejects_future_schema() {
        let dir = database();
        let conn = Connection::open(dir.path().join("checkpoints.db")).unwrap();
        write(&conn, "user_timezone", &json!("America/Sao_Paulo")).unwrap();
        let result = execute(
            "/admin/timezone",
            "GET",
            "root",
            None,
            Value::Null,
            dir.path().into(),
        )
        .unwrap();
        assert_eq!(result["timezone"], "America/Sao_Paulo");
        conn.execute("UPDATE vectora_settings_schema SET version=2", [])
            .unwrap();
        assert!(
            execute(
                "/admin/timezone",
                "PATCH",
                "root",
                None,
                json!({"timezone":"UTC"}),
                dir.path().into()
            )
            .is_err()
        );
        assert_eq!(read(&conn, "user_timezone").unwrap(), "America/Sao_Paulo");
    }

    #[test]
    fn preferences_isolate_users_workspaces_and_revisions() {
        let dir = database();
        let call = |user: &str, workspace: Option<&str>, body: Value| {
            execute(
                "/settings/prefs",
                "PATCH",
                user,
                workspace,
                body,
                dir.path().into(),
            )
        };
        call(
            "alice",
            None,
            json!({"theme":"dark","decisionModelsEnabled":true}),
        )
        .unwrap();
        call(
            "alice",
            Some("workspace"),
            json!({"decisionModelsEnabled":false}),
        )
        .unwrap();
        call("bob", None, json!({"theme":"light"})).unwrap();
        let read = |user, workspace| {
            execute(
                "/settings/prefs",
                "GET",
                user,
                workspace,
                Value::Null,
                dir.path().into(),
            )
            .unwrap()
        };
        assert_eq!(read("alice", None)["decisionModelsEnabled"], true);
        assert_eq!(
            read("alice", Some("workspace"))["decisionModelsEnabled"],
            false
        );
        assert_eq!(read("bob", None), json!({"theme":"light"}));
        assert!(call("alice", None, json!({"theme":"light","token":"secret"})).is_err());
        assert_eq!(read("alice", None)["theme"], "dark");
    }

    #[test]
    fn rejects_invalid_limits_and_timezone_atomically() {
        let dir = database();
        assert!(
            execute(
                "/admin/media-limits",
                "PATCH",
                "root",
                None,
                json!({"pdf_pages":25,"quality":999}),
                dir.path().into()
            )
            .is_err()
        );
        let limits = execute(
            "/admin/media-limits",
            "GET",
            "root",
            None,
            Value::Null,
            dir.path().into(),
        )
        .unwrap();
        assert_eq!(limits["pdf_pages"]["value"], 20);
        assert!(
            execute(
                "/admin/timezone",
                "PATCH",
                "root",
                None,
                json!({"timezone":"Mars/Olympus"}),
                dir.path().into()
            )
            .is_err()
        );
        assert!(
            execute(
                "/admin/timezone",
                "PATCH",
                "root",
                None,
                json!({"timezone":42}),
                dir.path().into()
            )
            .is_err()
        );
    }
}
