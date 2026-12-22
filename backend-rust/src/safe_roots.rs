//! Administrative safe roots. The file and lock are shared with the Python fallback.
use std::{
    env,
    fs::{self, OpenOptions},
    io::Write,
    path::{Path, PathBuf},
};

use axum::{
    Json,
    body::to_bytes,
    extract::Request,
    http::StatusCode,
    response::{IntoResponse, Response},
};
use chrono::Utc;
use fs2::FileExt;
use serde::{Deserialize, Serialize};
use serde_json::{Value, json};
use sha2::{Digest, Sha256};

use crate::{Host, settings};

#[derive(Clone, Debug, Deserialize, Serialize)]
struct Root {
    id: String,
    path: String,
    label: String,
    created_at: String,
    created_by: String,
    #[serde(default)]
    builtin: bool,
    archived_at: Option<String>,
}

#[derive(Deserialize, Serialize, Default)]
struct Registry {
    roots: Vec<Root>,
}

fn id(path: &Path) -> String {
    format!("{:x}", Sha256::digest(path.to_string_lossy().as_bytes()))[..8].to_owned()
}

fn user_home() -> Result<PathBuf, StatusCode> {
    env::var_os(if cfg!(windows) { "USERPROFILE" } else { "HOME" })
        .map(PathBuf::from)
        .ok_or(StatusCode::SERVICE_UNAVAILABLE)
}

fn expand(path: &str) -> Result<PathBuf, StatusCode> {
    if path == "~" {
        return user_home();
    }
    if let Some(rest) = path.strip_prefix("~/").or_else(|| path.strip_prefix("~\\")) {
        return Ok(user_home()?.join(rest));
    }
    Ok(PathBuf::from(path))
}

fn builtin_path() -> Result<PathBuf, StatusCode> {
    let home = user_home()?;
    if let Ok(path) = env::var("VECTORA_WORKSPACES_ROOT")
        && !path.is_empty()
    {
        return resolve(&expand(&path)?);
    }
    let mut documents = home.join("Documents");
    if cfg!(target_os = "linux") {
        let config = env::var_os("XDG_CONFIG_HOME")
            .map(PathBuf::from)
            .filter(|p| p.is_absolute())
            .unwrap_or_else(|| home.join(".config"));
        if let Ok(content) = fs::read_to_string(config.join("user-dirs.dirs")) {
            for line in content.lines() {
                if let Some(raw) = line.strip_prefix("XDG_DOCUMENTS_DIR=") {
                    let value = raw
                        .trim()
                        .trim_matches('"')
                        .replace("${HOME}", &home.to_string_lossy())
                        .replace("$HOME", &home.to_string_lossy());
                    let candidate = PathBuf::from(value);
                    if candidate.is_absolute() {
                        documents = candidate;
                    }
                }
            }
        }
    }
    resolve(&documents.join("vectora"))
}

fn resolve(path: &Path) -> Result<PathBuf, StatusCode> {
    use std::path::Component;
    let absolute = std::path::absolute(path).map_err(|_| StatusCode::BAD_REQUEST)?;
    let mut result = PathBuf::new();
    for component in absolute.components() {
        match component {
            Component::CurDir => {}
            Component::ParentDir => {
                result.pop();
            }
            _ => {
                result.push(component.as_os_str());
                if let Ok(resolved) = fs::canonicalize(&result) {
                    result = resolved;
                }
            }
        }
    }
    Ok(result)
}

fn save(path: &Path, registry: &Registry) -> Result<(), StatusCode> {
    let dir = path.parent().ok_or(StatusCode::SERVICE_UNAVAILABLE)?;
    let mut tmp =
        tempfile::NamedTempFile::new_in(dir).map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?;
    serde_json::to_writer_pretty(&mut tmp, registry)
        .map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?;
    tmp.flush().map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?;
    tmp.as_file()
        .sync_all()
        .map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?;
    tmp.persist(path)
        .map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?;
    #[cfg(unix)]
    fs::File::open(dir)
        .and_then(|f| f.sync_all())
        .map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?;
    Ok(())
}

fn operate(
    home: PathBuf,
    method: &str,
    root_id: Option<&str>,
    restore: bool,
    user: &str,
    body: Value,
) -> Result<Value, StatusCode> {
    fs::create_dir_all(&home).map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?;
    let path = home.join("safe_roots.json");
    let lock = OpenOptions::new()
        .read(true)
        .write(true)
        .create(true)
        .truncate(false)
        .open(home.join("safe_roots.json.lock"))
        .map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?;
    lock.lock_exclusive()
        .map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?;
    // O descritor mantém o lock até o fim da operação, inclusive em erros.
    let mut registry: Registry = match fs::read(&path) {
        Ok(bytes) => serde_json::from_slice(&bytes).map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?,
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => Registry::default(),
        Err(_) => return Err(StatusCode::SERVICE_UNAVAILABLE),
    };
    let builtin = builtin_path()?;
    let builtin_id = id(&builtin);
    let mut dirty = false;
    let previous_count = registry.roots.len();
    registry.roots.retain(|r| !r.builtin || r.id == builtin_id);
    dirty |= registry.roots.len() != previous_count;
    if let Some(root) = registry.roots.iter_mut().find(|r| r.id == builtin_id) {
        if !root.builtin {
            root.builtin = true;
            dirty = true;
        }
    } else {
        registry.roots.push(Root {
            id: builtin_id,
            path: builtin.to_string_lossy().into_owned(),
            label: "Workspaces Vectora".into(),
            created_at: Utc::now().to_rfc3339(),
            created_by: "system".into(),
            builtin: true,
            archived_at: None,
        });
        dirty = true;
    }
    let result = if method == "GET" {
        registry
            .roots
            .sort_by_key(|r| (!r.builtin, r.label.to_lowercase()));
        json!({"roots":registry.roots})
    } else if method == "POST" && root_id.is_none() {
        let obj = body.as_object().ok_or(StatusCode::UNPROCESSABLE_ENTITY)?;
        if obj.keys().any(|k| k != "path" && k != "label") {
            return Err(StatusCode::UNPROCESSABLE_ENTITY);
        }
        let raw = obj
            .get("path")
            .and_then(Value::as_str)
            .ok_or(StatusCode::UNPROCESSABLE_ENTITY)?;
        let label = obj
            .get("label")
            .map(|v| v.as_str().ok_or(StatusCode::UNPROCESSABLE_ENTITY))
            .transpose()?
            .unwrap_or("")
            .trim();
        let target = fs::canonicalize(expand(raw)?).map_err(|_| StatusCode::BAD_REQUEST)?;
        if !target.is_dir() {
            return Err(StatusCode::BAD_REQUEST);
        }
        let key = id(&target);
        let root = if let Some(root) = registry.roots.iter_mut().find(|r| r.id == key) {
            if root.archived_at.take().is_some() {
                dirty = true;
            }
            root.clone()
        } else {
            let root = Root {
                id: key,
                path: target.to_string_lossy().into_owned(),
                label: if label.is_empty() {
                    target
                        .file_name()
                        .map(|s| s.to_string_lossy().into_owned())
                        .unwrap_or_else(|| target.to_string_lossy().into_owned())
                } else {
                    label.into()
                },
                created_at: Utc::now().to_rfc3339(),
                created_by: user.into(),
                builtin: false,
                archived_at: None,
            };
            registry.roots.push(root.clone());
            dirty = true;
            root
        };
        json!({"status":"created","root":root})
    } else {
        let root = registry
            .roots
            .iter_mut()
            .find(|r| Some(r.id.as_str()) == root_id)
            .ok_or(StatusCode::NOT_FOUND)?;
        let status = match (method, restore) {
            ("PATCH", false) => {
                let obj = body.as_object().ok_or(StatusCode::UNPROCESSABLE_ENTITY)?;
                if obj.len() != 1 {
                    return Err(StatusCode::UNPROCESSABLE_ENTITY);
                }
                let label = obj
                    .get("label")
                    .and_then(Value::as_str)
                    .ok_or(StatusCode::UNPROCESSABLE_ENTITY)?
                    .trim();
                if !label.is_empty() {
                    root.label = label.into();
                }
                "updated"
            }
            ("DELETE", false) => {
                if root.builtin {
                    return Err(StatusCode::BAD_REQUEST);
                }
                root.archived_at = Some(Utc::now().to_rfc3339());
                "archived"
            }
            ("POST", true) => {
                root.archived_at = None;
                "restored"
            }
            _ => return Err(StatusCode::NOT_FOUND),
        };
        dirty = true;
        json!({"status":status,"root":root})
    };
    if dirty {
        save(&path, &registry)?;
    }
    Ok(result)
}

pub fn handles(path: &str, method: &str) -> bool {
    let parts: Vec<_> = path.split('/').collect();
    match parts.as_slice() {
        ["", "admin", "safe-roots"] => matches!(method, "GET" | "POST"),
        ["", "admin", "safe-roots", id] => !id.is_empty() && matches!(method, "PATCH" | "DELETE"),
        ["", "admin", "safe-roots", id, "restore"] => !id.is_empty() && method == "POST",
        _ => false,
    }
}

async fn run(host: Host, request: Request) -> Result<Value, StatusCode> {
    let principal = settings::identity(&host, request.headers()).await?;
    if !matches!(principal.role.as_str(), "admin" | "root") {
        return Err(StatusCode::FORBIDDEN);
    }
    let parts: Vec<String> = request.uri().path().split('/').map(str::to_owned).collect();
    let root_id = parts.get(3).cloned();
    let restore = parts.get(4).is_some();
    let method = request.method().as_str().to_owned();
    let body = if matches!(method.as_str(), "POST" | "PATCH") && !restore {
        let bytes = to_bytes(request.into_body(), 16384)
            .await
            .map_err(|_| StatusCode::PAYLOAD_TOO_LARGE)?;
        serde_json::from_slice(&bytes).map_err(|_| StatusCode::UNPROCESSABLE_ENTITY)?
    } else {
        Value::Null
    };
    let home = settings::home()?;
    tokio::task::spawn_blocking(move || {
        operate(
            home,
            &method,
            root_id.as_deref(),
            restore,
            &principal.id,
            body,
        )
    })
    .await
    .map_err(|_| StatusCode::SERVICE_UNAVAILABLE)?
}

pub async fn handle(host: Host, request: Request) -> Response {
    match run(host, request).await {
        Ok(value) => Json(value).into_response(),
        Err(status) => (
            status,
            Json(json!({"detail":status.canonical_reason().unwrap_or("Safe root error")})),
        )
            .into_response(),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn root_lifecycle_preserves_registry_and_protects_builtin() {
        let dir = tempfile::tempdir().unwrap();
        let target = dir.path().join("workspace");
        fs::create_dir(&target).unwrap();
        let home = dir.path().join("home");
        let created = operate(
            home.clone(),
            "POST",
            None,
            false,
            "admin",
            json!({"path":target,"label":"Projeto"}),
        )
        .unwrap();
        let root_id = created["root"]["id"].as_str().unwrap();
        assert_eq!(root_id, id(&fs::canonicalize(&target).unwrap()));
        let archived = operate(
            home.clone(),
            "DELETE",
            Some(root_id),
            false,
            "admin",
            Value::Null,
        )
        .unwrap();
        assert!(archived["root"]["archived_at"].is_string());
        let restored = operate(
            home.clone(),
            "POST",
            Some(root_id),
            true,
            "admin",
            Value::Null,
        )
        .unwrap();
        assert!(restored["root"]["archived_at"].is_null());
        let listed = operate(home.clone(), "GET", None, false, "admin", Value::Null).unwrap();
        let builtin = listed["roots"]
            .as_array()
            .unwrap()
            .iter()
            .find(|r| r["builtin"] == true)
            .unwrap();
        assert_eq!(
            operate(
                home,
                "DELETE",
                builtin["id"].as_str(),
                false,
                "admin",
                Value::Null
            ),
            Err(StatusCode::BAD_REQUEST)
        );
    }
}
