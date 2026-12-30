//! Vectora's product host for the shared Engine and the Python compatibility bridge.

use std::{net::SocketAddr, path::PathBuf, sync::Arc, time::Duration};
use tokio::sync::Semaphore;

use axum::{
    Router,
    body::Body,
    extract::{Request, State},
    http::{HeaderMap, HeaderName, StatusCode, Uri, header},
    response::{IntoResponse, Response},
    routing::{any, get, post},
};
use http_body_util::BodyExt;
use hyper_util::{
    client::legacy::{Client, connect::HttpConnector},
    rt::{TokioExecutor, TokioIo},
};
use vectora_protocol::{
    Capabilities, CapabilitiesBackend, Capability, EngineContract, EngineContracts,
};

/// A Engine entra no produto só pelo núcleo.
pub use vectora_core::engine;
pub use vectora_core::{apply_product_schema, product_home, provider_config};

mod safe_roots;
mod settings;

#[derive(Clone)]
pub struct Host {
    upstream: SocketAddr,
    client: Client<HttpConnector, Body>,
    provider: Option<Arc<Provider>>,
    streams: Arc<Semaphore>,
    bridge_token: Option<Arc<str>>,
    home: Option<PathBuf>,
}

// Credentials belong to one host-configured destination and model.
struct Provider {
    base_url: String,
    model: String,
    api_key: Option<String>,
}

impl Host {
    pub fn new(upstream: SocketAddr) -> Result<Self, &'static str> {
        if !upstream.ip().is_loopback() || upstream.port() == 0 {
            return Err("Python bridge must use a loopback address and a nonzero port");
        }
        let mut connector = HttpConnector::new();
        connector.set_connect_timeout(Some(Duration::from_secs(10)));
        Ok(Self {
            upstream,
            client: Client::builder(TokioExecutor::new()).build(connector),
            provider: None,
            streams: Arc::new(Semaphore::new(4)),
            bridge_token: None,
            home: None,
        })
    }

    /// Fixa a home do produto; sem isto o núcleo resolve pelo ambiente.
    pub fn with_home(mut self, home: PathBuf) -> Self {
        self.home = Some(home);
        self
    }

    pub(crate) fn home(&self) -> Result<PathBuf, StatusCode> {
        match &self.home {
            Some(home) => Ok(home.clone()),
            None => vectora_core::product_home().map_err(|_| StatusCode::SERVICE_UNAVAILABLE),
        }
    }

    /// Authenticate calls to the private Python bridge in packaged desktop mode.
    pub fn with_bridge_token(mut self, token: String) -> Self {
        self.bridge_token = Some(token.into());
        self
    }

    /// Configure the only provider destination that native chat may contact.
    pub fn with_provider(
        mut self,
        base_url: String,
        model: String,
        api_key: Option<String>,
    ) -> Result<Self, &'static str> {
        if model.trim().is_empty() || base_url.trim() != base_url {
            return Err("Invalid provider configuration");
        }
        engine::chat::OpenAiCompatibleClient::new(engine::chat::OpenAiCompatibleConfig::new(
            &base_url,
        ))
        .map_err(|_| "Invalid provider configuration")?;
        self.provider = Some(Arc::new(Provider {
            base_url,
            model,
            api_key,
        }));
        Ok(self)
    }

    /// Registro de módulos e capacidades com dono Rust ou Python.
    ///
    /// Cada crate de módulo entra aqui no seu PR; capacidade com dono
    /// Python continua terceirizada pela ponte até a crate amadurecer.
    pub fn module_registry() -> vectora_core::Registry {
        vectora_core::Registry::new(vec![
            vectora_core::registry::MODULE,
            vectora_settings::MODULE,
            vectora_auth::MODULE,
            vectora_identity::MODULE,
            vectora_models::MODULE,
            vectora_storage::MODULE,
            vectora_conversations::MODULE,
            vectora_chat::MODULE,
            vectora_tools::MODULE,
            vectora_mcp::MODULE,
            vectora_memory::MODULE,
            vectora_files::MODULE,
            vectora_scheduling::MODULE,
            vectora_sandbox::MODULE,
            vectora_onboarding::MODULE,
            vectora_integrations::MODULE,
        ])
        .expect("registro de módulos sem duplicatas")
    }

    pub fn router(self) -> Router {
        Router::new()
            .route("/health/live", get(liveness))
            .route("/protocol/modules", get(modules))
            .route("/protocol/engine/contracts", get(engine_contracts))
            .route(
                "/protocol/engine/context/project-byte-bounded",
                post(project_context),
            )
            .route("/protocol/engine/chat/stream", post(engine_chat_stream))
            .route("/settings/transfer/{kind}/{operation}", post(transfer))
            .route(
                "/vectora.chat.v1.ThreadService/GetThreadPins",
                post(thread_pins),
            )
            .route("/tools/usage", get(tool_usage))
            .route(
                "/vectora.workspace.v1.WorkspaceService/ListWorkspaces",
                get(list_workspaces),
            )
            .route(
                "/vectora.workspace.v1.WorkspaceService/GetActiveWorkspace",
                get(active_workspace),
            )
            .route(
                "/vectora.chat.v1.ThreadService/SetThreadPins",
                post(set_thread_pins),
            )
            .fallback(any(forward))
            .with_state(self)
    }
}

/// Papel mínimo de cada operação nativa do host. É a política de RBAC do
/// produto aplicada no próprio Rust: identidade e autorização não passam
/// mais pela ponte Python.
fn capability_min_role(capability: &str) -> Option<&'static str> {
    Some(match capability {
        "engine.contracts"
        | "settings.preferences.read"
        | "settings.preferences.write"
        | "settings.rag" => "viewer",
        "engine.context.project_byte_bounded"
        | "transfer.config.export"
        | "transfer.config.import"
        | "engine.chat.stream" => "member",
        "settings.timezone"
        | "settings.media_limits"
        | "settings.media_models"
        | "settings.transcription"
        | "settings.image_fallback"
        | "settings.server.read"
        | "settings.safe_roots"
        | "settings.storage.preferences"
        | "transfer.users.export"
        | "transfer.users.import"
        | "transfer.data.export"
        | "transfer.data.import" => "admin",
        "settings.server.write" => "root",
        _ => return None,
    })
}

fn role_level(role: &str) -> i32 {
    match role {
        "viewer" => 0,
        "member" => 1,
        "admin" => 2,
        "root" => 3,
        _ => -1,
    }
}

/// Autentica e autoriza uma operação nativa sem sair do host: o principal
/// vem do núcleo (JWT HS256 + role atual no SQLite, ou usuário local
/// virtual com auth desligada) e o RBAC é conferido aqui.
async fn authenticate(host: &Host, headers: &HeaderMap, capability: &str) -> Result<(), Response> {
    let Some(min_role) = capability_min_role(capability) else {
        return Err(StatusCode::FORBIDDEN.into_response());
    };
    let principal = settings::identity(host, headers)
        .await
        .map_err(|status| status.into_response())?;
    if role_level(&principal.role) < role_level(min_role) {
        return Err(StatusCode::FORBIDDEN.into_response());
    }
    Ok(())
}

/// Explicit byte-bounded projection. Callers must choose it only for models
/// whose tokenizer satisfies the Engine's byte-bound assumption.
#[derive(serde::Deserialize)]
#[serde(deny_unknown_fields)]
struct ProjectionRequest {
    chat: engine::chat::ChatRequest,
    budget: engine::context_window::ContextBudget,
}

async fn project_context(State(host): State<Host>, request: Request) -> Response {
    if let Err(response) = authenticate(
        &host,
        request.headers(),
        "engine.context.project_byte_bounded",
    )
    .await
    {
        return response;
    }
    let json = request
        .headers()
        .get(header::CONTENT_TYPE)
        .and_then(|value| value.to_str().ok())
        .and_then(|value| value.split(';').next())
        .is_some_and(|value| value.trim().eq_ignore_ascii_case("application/json"));
    if !json {
        return StatusCode::UNSUPPORTED_MEDIA_TYPE.into_response();
    }
    let bytes = match axum::body::to_bytes(request.into_body(), 256 * 1024).await {
        Ok(bytes) => bytes,
        Err(_) => return StatusCode::PAYLOAD_TOO_LARGE.into_response(),
    };
    let mut input: ProjectionRequest = match serde_json::from_slice(&bytes) {
        Ok(input) => input,
        Err(_) => return StatusCode::BAD_REQUEST.into_response(),
    };
    if input.chat.contract_version != engine::chat::CHAT_CONTRACT_VERSION {
        return (
            StatusCode::UNPROCESSABLE_ENTITY,
            axum::Json(serde_json::json!({
                "code": "CONTRACT_VERSION", "message": "Unsupported chat contract version"
            })),
        )
            .into_response();
    }
    match engine::context_window::project_byte_bounded_request(&mut input.chat, input.budget) {
        Ok(projection) => axum::Json(serde_json::json!({
            "projection": projection,
            "chat": input.chat
        }))
        .into_response(),
        Err(_) => (
            StatusCode::UNPROCESSABLE_ENTITY,
            axum::Json(serde_json::json!({
                "code": "CONTEXT_PROJECTION", "message": "Invalid context projection"
            })),
        )
            .into_response(),
    }
}

#[derive(serde::Deserialize)]
#[serde(deny_unknown_fields)]
struct EngineChatRequest {
    base_url: String,
    chat: engine::chat::ChatRequest,
}

/// Streams Engine events. Tool calls are returned as data and never executed here.
async fn engine_chat_stream(State(host): State<Host>, request: Request) -> Response {
    use axum::response::sse::{Event, Sse};
    use futures_util::StreamExt;
    use std::convert::Infallible;

    if let Err(response) = authenticate(&host, request.headers(), "engine.chat.stream").await {
        return response;
    }
    let json = request
        .headers()
        .get(header::CONTENT_TYPE)
        .and_then(|value| value.to_str().ok())
        .and_then(|value| value.split(';').next())
        .is_some_and(|value| value.trim().eq_ignore_ascii_case("application/json"));
    if !json {
        return StatusCode::UNSUPPORTED_MEDIA_TYPE.into_response();
    }
    let bytes = match axum::body::to_bytes(request.into_body(), 256 * 1024).await {
        Ok(bytes) => bytes,
        Err(_) => return StatusCode::PAYLOAD_TOO_LARGE.into_response(),
    };
    let input: EngineChatRequest = match serde_json::from_slice(&bytes) {
        Ok(input) => input,
        Err(_) => return StatusCode::BAD_REQUEST.into_response(),
    };
    let Some(provider) = host.provider.as_ref() else {
        return StatusCode::SERVICE_UNAVAILABLE.into_response();
    };
    if input.base_url != provider.base_url || input.chat.model != provider.model {
        return StatusCode::FORBIDDEN.into_response();
    }
    let permit = match host.streams.clone().try_acquire_owned() {
        Ok(permit) => permit,
        Err(_) => return StatusCode::TOO_MANY_REQUESTS.into_response(),
    };
    let mut config = engine::chat::OpenAiCompatibleConfig::new(&provider.base_url);
    if let Some(key) = &provider.api_key {
        config = config.api_key(key);
    }
    let client =
        match engine::chat::OpenAiCompatibleClient::new(config) {
            Ok(client) => client,
            Err(_) => return (
                StatusCode::BAD_REQUEST,
                axum::Json(serde_json::json!({
                    "code": "PROVIDER_CONFIGURATION", "message": "Invalid provider configuration"
                })),
            )
                .into_response(),
        };
    let stream = match client.stream(input.chat).await {
        Ok(stream) => stream,
        Err(_) => {
            return (
                StatusCode::BAD_GATEWAY,
                axum::Json(serde_json::json!({
                    "code": "PROVIDER_STREAM", "message": "Provider stream failed"
                })),
            )
                .into_response();
        }
    };
    let run_id = uuid::Uuid::new_v4().to_string();
    let mut seq = 0_u64;
    let events =
        stream.map(move |result| {
            // The permit lives for the entire stream, including client cancellation.
            let _keep_alive = &permit;
            seq += 1;
            let event_id = format!("{run_id}:{seq}");
            let mut value = match result {
            Ok(event) => serde_json::to_value(event).unwrap_or_else(|_| serde_json::json!({
                "type": "error", "code": "PROVIDER_STREAM", "message": "Event encoding failed"
            })),
            Err(_) => serde_json::json!({
                "type": "error", "code": "PROVIDER_STREAM", "message": "Provider stream failed"
            }),
        };
            if let Some(object) = value.as_object_mut() {
                object.insert("seq".into(), seq.into());
                object.insert("event_id".into(), event_id.clone().into());
            }
            let event = Event::default().id(event_id).json_data(value);
            Ok::<_, Infallible>(event.unwrap_or_else(|_| Event::default().event("encoding_error")))
        });
    Sse::new(events).into_response()
}

#[derive(serde::Deserialize)]
struct ThreadPinsRequest {
    thread_id: String,
    #[serde(default)]
    pins: Vec<String>,
}

async fn thread_pins(State(host): State<Host>, request: Request) -> Response {
    if let Err(response) = authenticate(&host, request.headers(), "threads.pins").await {
        return response;
    }
    let Ok(bytes) = axum::body::to_bytes(request.into_body(), 256 * 1024).await else {
        return StatusCode::PAYLOAD_TOO_LARGE.into_response();
    };
    let Ok(input) = serde_json::from_slice::<ThreadPinsRequest>(&bytes) else {
        return StatusCode::BAD_REQUEST.into_response();
    };
    let Ok(home) = host.home() else {
        return StatusCode::SERVICE_UNAVAILABLE.into_response();
    };
    let thread_id = input.thread_id.clone();
    let pins = tokio::task::spawn_blocking(move || vectora_core::thread_pins(&home, &thread_id))
        .await
        .unwrap_or_default();
    axum::Json(serde_json::json!({"thread_id": input.thread_id, "pins": pins})).into_response()
}

async fn set_thread_pins(State(host): State<Host>, request: Request) -> Response {
    if let Err(response) = authenticate(&host, request.headers(), "threads.pins").await {
        return response;
    }
    let Ok(bytes) = axum::body::to_bytes(request.into_body(), 256 * 1024).await else {
        return StatusCode::PAYLOAD_TOO_LARGE.into_response();
    };
    let Ok(input) = serde_json::from_slice::<ThreadPinsRequest>(&bytes) else {
        return StatusCode::BAD_REQUEST.into_response();
    };
    let Ok(home) = host.home() else {
        return StatusCode::SERVICE_UNAVAILABLE.into_response();
    };
    let thread_id = input.thread_id.clone();
    let pins = input.pins.clone();
    let result = tokio::task::spawn_blocking(move || {
        vectora_core::set_thread_pins(&home, &thread_id, &pins)
    })
    .await;
    match result {
        Ok(Ok(pins)) => axum::Json(serde_json::json!({"thread_id": input.thread_id, "pins": pins}))
            .into_response(),
        _ => StatusCode::SERVICE_UNAVAILABLE.into_response(),
    }
}

async fn tool_usage(State(host): State<Host>, request: Request) -> Response {
    let principal = match settings::identity(&host, request.headers()).await {
        Ok(principal) => principal,
        Err(status) => return status.into_response(),
    };
    let Ok(home) = host.home() else {
        return StatusCode::SERVICE_UNAVAILABLE.into_response();
    };
    let usage =
        tokio::task::spawn_blocking(move || vectora_core::tool_usage_7d(&home, &principal.id))
            .await
            .unwrap_or_default();
    axum::Json(serde_json::json!({"window_days": 7, "usage": usage})).into_response()
}

async fn workspaces_for(
    host: &Host,
    headers: &HeaderMap,
) -> Result<(Vec<serde_json::Value>, Option<String>), Response> {
    let principal = settings::identity(host, headers)
        .await
        .map_err(|status| status.into_response())?;
    let home = host.home().map_err(|status| status.into_response())?;
    tokio::task::spawn_blocking(move || {
        vectora_core::workspaces(&home, &principal.id, &principal.role)
    })
    .await
    .map_err(|_| StatusCode::SERVICE_UNAVAILABLE.into_response())
}

async fn list_workspaces(State(host): State<Host>, request: Request) -> Response {
    match workspaces_for(&host, request.headers()).await {
        Ok((workspaces, active_id)) => {
            axum::Json(serde_json::json!({"workspaces": workspaces, "active_id": active_id}))
                .into_response()
        }
        Err(response) => response,
    }
}

async fn active_workspace(State(host): State<Host>, request: Request) -> Response {
    match workspaces_for(&host, request.headers()).await {
        Ok((workspaces, active_id)) => {
            let workspace = active_id.and_then(|id| {
                workspaces
                    .into_iter()
                    .find(|ws| ws.get("id").and_then(|value| value.as_str()) == Some(&id))
            });
            axum::Json(serde_json::json!({"workspace": workspace})).into_response()
        }
        Err(response) => response,
    }
}

/// Report the versions of the Engine contracts linked into this host.
async fn engine_contracts(State(host): State<Host>, request: Request) -> Response {
    if let Err(response) = authenticate(&host, request.headers(), "engine.contracts").await {
        return response;
    }
    let versions = [
        ("chat", engine::chat::CHAT_CONTRACT_VERSION.to_string()),
        (
            "context",
            engine::context_window::PROJECTION_VERSION.to_string(),
        ),
        ("harness", engine::harness::RUN_CONTRACT_VERSION.to_string()),
        (
            "host_identity",
            engine::harness::HOST_IDENTITY_CONTRACT_VERSION.to_string(),
        ),
        (
            "storage",
            engine::storage::STORAGE_CONTRACT_VERSION.to_string(),
        ),
        ("skills", engine::skills::SKILL_CONTRACT_VERSION.to_string()),
        ("acp", engine::acp::ACP_PROTOCOL_VERSION.to_string()),
    ];
    let inventory = EngineContracts {
        engine_version: Some(engine::VERSION.to_owned()),
        contracts: versions
            .into_iter()
            .map(|(id, version)| EngineContract {
                id: id.to_owned(),
                version,
            })
            .collect(),
    };
    axum::Json(inventory).into_response()
}

fn correlation_id(value: Option<&axum::http::HeaderValue>) -> String {
    value
        .and_then(|value| value.to_str().ok())
        .filter(|value| {
            !value.is_empty()
                && value.len() <= 128
                && value
                    .bytes()
                    .all(|byte| byte.is_ascii_alphanumeric() || b"._:-".contains(&byte))
        })
        .map(str::to_owned)
        .unwrap_or_else(|| uuid::Uuid::new_v4().to_string())
}

async fn modules() -> Response {
    let registry = Host::module_registry();
    axum::Json(serde_json::json!({
        "modules": registry.modules(),
        "outsourced": registry.outsourced().iter()
            .map(|(module, capability)| serde_json::json!({
                "module": module,
                "capability": capability,
                "owner": "python",
            }))
            .collect::<Vec<_>>(),
    }))
    .into_response()
}

async fn liveness(headers: HeaderMap) -> Response {
    let mut response = axum::Json(serde_json::json!({
        "status": "live",
        "version": env!("VECTORA_PRODUCT_VERSION")
    }))
    .into_response();
    for name in ["x-correlation-id", "x-request-id"] {
        let id = correlation_id(headers.get(name));
        response.headers_mut().insert(name, id.parse().unwrap());
    }
    response
        .headers_mut()
        .insert("x-vectora-contract-version", "1".parse().unwrap());
    response
}

fn strip_hop_headers(headers: &mut HeaderMap, upgrading: bool) {
    let nominated: Vec<HeaderName> = headers
        .get(header::CONNECTION)
        .and_then(|value| value.to_str().ok())
        .unwrap_or_default()
        .split(',')
        .filter_map(|name| HeaderName::from_bytes(name.trim().as_bytes()).ok())
        .collect();
    for name in nominated {
        if !(upgrading && name == header::UPGRADE) {
            headers.remove(name);
        }
    }
    for name in [
        "connection",
        "keep-alive",
        "proxy-authenticate",
        "proxy-authorization",
        "te",
        "trailer",
        "transfer-encoding",
        "upgrade",
    ] {
        if upgrading && matches!(name, "connection" | "upgrade") {
            continue;
        }
        headers.remove(name);
    }
}

/// Validates portable files natively before delegating authorized storage operations.
async fn transfer(State(host): State<Host>, request: Request) -> Response {
    use base64::{Engine as _, engine::general_purpose::STANDARD};
    use vectora_transfer::Kind;

    let path = request.uri().path().to_owned();
    let parts: Vec<_> = path.split('/').collect();
    if parts.len() != 5 {
        return StatusCode::NOT_FOUND.into_response();
    }
    let kind = match parts[3] {
        "config" => Kind::Config,
        "users" => Kind::Users,
        "data" => Kind::Data,
        _ => return StatusCode::NOT_FOUND.into_response(),
    };
    let operation = match parts[4] {
        "export" => "export",
        "inspect" | "apply" => "import",
        _ => return StatusCode::NOT_FOUND.into_response(),
    };
    let capability = format!("transfer.{}.{}", parts[3], operation);
    if let Err(response) = authenticate(&host, request.headers(), &capability).await {
        return response;
    }
    if kind == Kind::Config {
        return settings::transfer_config(host, request, parts[4]).await;
    }
    let (head, body) = request.into_parts();
    let bytes = match axum::body::to_bytes(body, 45 * 1024 * 1024).await {
        Ok(bytes) => bytes,
        Err(_) => return StatusCode::PAYLOAD_TOO_LARGE.into_response(),
    };
    let input: serde_json::Value = match serde_json::from_slice(&bytes) {
        Ok(value) => value,
        Err(_) => return StatusCode::BAD_REQUEST.into_response(),
    };
    let password = input["password"].as_str();
    if parts[4] != "export" {
        let file = match input["file"].as_str().and_then(|s| STANDARD.decode(s).ok()) {
            Some(file) => file,
            None => return StatusCode::UNPROCESSABLE_ENTITY.into_response(),
        };
        let password = password.map(str::to_owned);
        if tokio::task::spawn_blocking(move || {
            vectora_transfer::inspect(&file, kind, password.as_deref())
        })
        .await
        .map(|result| result.is_err())
        .unwrap_or(true)
        {
            return StatusCode::UNPROCESSABLE_ENTITY.into_response();
        }
        return forward(State(host), Request::from_parts(head, Body::from(bytes))).await;
    }
    let password = password.map(str::to_owned);
    let response = forward(State(host), Request::from_parts(head, Body::from(bytes))).await;
    if !response.status().is_success() {
        return response;
    }
    let bytes = match axum::body::to_bytes(response.into_body(), 45 * 1024 * 1024).await {
        Ok(bytes) => bytes,
        Err(_) => return StatusCode::BAD_GATEWAY.into_response(),
    };
    let result: serde_json::Value = match serde_json::from_slice(&bytes) {
        Ok(value) => value,
        Err(_) => return StatusCode::BAD_GATEWAY.into_response(),
    };
    let file = match result["file"]
        .as_str()
        .and_then(|s| STANDARD.decode(s).ok())
    {
        Some(file) => file,
        None => return StatusCode::BAD_GATEWAY.into_response(),
    };
    let encoded = tokio::task::spawn_blocking(move || {
        let payload = vectora_transfer::inspect(&file, kind, password.as_deref())?;
        vectora_transfer::export(
            kind,
            &payload,
            password.as_deref(),
            env!("VECTORA_PRODUCT_VERSION"),
        )
    })
    .await;
    match encoded {
        Ok(Ok(bytes)) => {
            axum::Json(serde_json::json!({"file": STANDARD.encode(bytes)})).into_response()
        }
        _ => StatusCode::BAD_GATEWAY.into_response(),
    }
}

async fn forward(State(host): State<Host>, mut request: Request) -> Response {
    if safe_roots::handles(request.uri().path(), request.method().as_str()) {
        return safe_roots::handle(host, request).await;
    }
    if settings::handles(request.uri().path(), request.method().as_str()) {
        return settings::handle(host, request).await;
    }
    let discovery = request.method() == "GET" && request.uri().path() == "/protocol/capabilities";
    let upgrading = request.headers().contains_key(header::UPGRADE);
    let incoming_upgrade = upgrading.then(|| hyper::upgrade::on(&mut request));
    let path = request
        .uri()
        .path_and_query()
        .map(|p| p.as_str())
        .unwrap_or("/");
    let uri: Uri = match format!("http://{}{path}", host.upstream).parse() {
        Ok(uri) => uri,
        Err(_) => return StatusCode::BAD_REQUEST.into_response(),
    };
    *request.uri_mut() = uri;
    strip_hop_headers(request.headers_mut(), upgrading);
    request.headers_mut().remove("x-vectora-desktop-host");
    request.headers_mut().remove("x-vectora-rust-bridge");
    if let Some(token) = &host.bridge_token {
        match axum::http::HeaderValue::from_bytes(token.as_bytes()) {
            Ok(value) => {
                request.headers_mut().insert("x-vectora-rust-bridge", value);
            }
            Err(_) => return StatusCode::BAD_GATEWAY.into_response(),
        }
    }
    // Bound the wait for response headers while allowing established streams.
    let mut response =
        match tokio::time::timeout(Duration::from_secs(30), host.client.request(request)).await {
            Ok(Ok(response)) => response,
            _ => return StatusCode::BAD_GATEWAY.into_response(),
        };

    if upgrading && response.status() == StatusCode::SWITCHING_PROTOCOLS {
        let upstream_upgrade = hyper::upgrade::on(&mut response);
        if let Some(incoming_upgrade) = incoming_upgrade {
            tokio::spawn(async move {
                if let (Ok(incoming), Ok(upstream)) =
                    tokio::join!(incoming_upgrade, upstream_upgrade)
                {
                    let mut incoming = TokioIo::new(incoming);
                    let mut upstream = TokioIo::new(upstream);
                    let _ = tokio::io::copy_bidirectional(&mut incoming, &mut upstream).await;
                }
            });
        }
    }
    strip_hop_headers(response.headers_mut(), upgrading);
    if discovery && response.status().is_success() {
        // The upstream authenticates the caller before the host changes its identity.
        let (mut parts, body) = response.into_parts();
        let bytes = match http_body_util::Limited::new(body, 64 * 1024)
            .collect()
            .await
        {
            Ok(body) => body.to_bytes(),
            Err(_) => return StatusCode::BAD_GATEWAY.into_response(),
        };
        let mut capabilities: Capabilities = match serde_json::from_slice(&bytes) {
            Ok(value) => value,
            Err(_) => return StatusCode::BAD_GATEWAY.into_response(),
        };
        capabilities.backend = CapabilitiesBackend::Rust;
        for (id, configured) in [
            ("engine.contracts", true),
            ("engine.context.project_byte_bounded", true),
            ("engine.chat.stream", host.provider.is_some()),
        ] {
            let authorized = if id == "engine.contracts" {
                Some(true)
            } else {
                capabilities
                    .capabilities
                    .iter()
                    .find(|entry| entry.id == id)
                    .and_then(|entry| entry.authorized)
            };
            capabilities.capabilities.retain(|entry| entry.id != id);
            capabilities.capabilities.push(Capability {
                id: id.to_owned(),
                implemented: true,
                installed: Some(true),
                configured: Some(configured),
                authorized,
            });
        }
        for &id in settings::CAPABILITIES {
            let authorized = capabilities
                .capabilities
                .iter()
                .find(|entry| entry.id == id)
                .and_then(|entry| entry.authorized);
            capabilities.capabilities.retain(|entry| entry.id != id);
            capabilities.capabilities.push(Capability {
                id: id.to_owned(),
                implemented: true,
                installed: Some(true),
                configured: Some(settings::configured(id)),
                authorized,
            });
        }
        let bytes = match serde_json::to_vec(&capabilities) {
            Ok(bytes) => bytes,
            Err(_) => return StatusCode::BAD_GATEWAY.into_response(),
        };
        parts.headers.remove(header::CONTENT_LENGTH);
        parts.headers.remove(header::CONTENT_ENCODING);
        parts
            .headers
            .insert(header::CONTENT_TYPE, "application/json".parse().unwrap());
        return Response::from_parts(parts, Body::from(bytes));
    }
    let (parts, body) = response.into_parts();
    Response::from_parts(parts, Body::new(body))
}

#[cfg(test)]
mod rbac_tests {
    use super::*;

    #[test]
    fn native_capabilities_have_local_roles() {
        assert_eq!(capability_min_role("engine.contracts"), Some("viewer"));
        assert_eq!(
            capability_min_role("engine.context.project_byte_bounded"),
            Some("member")
        );
        assert_eq!(capability_min_role("engine.chat.stream"), Some("member"));
        assert_eq!(capability_min_role("settings.server.write"), Some("root"));
        assert_eq!(
            capability_min_role("transfer.config.export"),
            Some("member")
        );
        assert_eq!(capability_min_role("transfer.users.import"), Some("admin"));
        assert_eq!(capability_min_role("desconhecida"), None);
        assert!(role_level("root") > role_level("admin"));
        assert!(role_level("member") > role_level("viewer"));
        assert_eq!(role_level("qualquer"), -1);
    }
}
