use axum::{Router, http::StatusCode, response::IntoResponse, routing::get};
use base64::{Engine as _, engine::general_purpose::URL_SAFE_NO_PAD};
use hmac::{Hmac, Mac};
use serde_json::json;
use sha2::Sha256;
use tokio::{
    io::{AsyncReadExt, AsyncWriteExt},
    net::TcpListener,
};
use vectora_backend::Host;

fn signed_token(user_id: &str) -> String {
    let header = URL_SAFE_NO_PAD.encode(br#"{"alg":"HS256","typ":"JWT"}"#);
    let payload =
        URL_SAFE_NO_PAD.encode(json!({"sub": user_id, "exp": 4_102_444_800_i64}).to_string());
    let message = format!("{header}.{payload}");
    let mut mac = Hmac::<Sha256>::new_from_slice(b"test-secret").unwrap();
    mac.update(message.as_bytes());
    format!(
        "{message}.{}",
        URL_SAFE_NO_PAD.encode(mac.finalize().into_bytes())
    )
}

fn home_with_admin() -> tempfile::TempDir {
    let home = tempfile::tempdir().unwrap();
    std::fs::write(home.path().join("auth.key"), "test-secret").unwrap();
    let conn = rusqlite::Connection::open(home.path().join("checkpoints.db")).unwrap();
    conn.execute_batch(
        "CREATE TABLE app_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL);\
         CREATE TABLE users (id TEXT PRIMARY KEY, role TEXT NOT NULL);\
         INSERT INTO users VALUES ('admin', 'admin'), ('member', 'member');",
    )
    .unwrap();
    home
}

#[tokio::test]
async fn native_settings_reject_unauthenticated_and_non_admin_requests() {
    // Identidade nativa: nenhum upstream de auth é consultado.
    let home = tempfile::tempdir().unwrap();
    std::fs::write(home.path().join("auth.key"), "test-secret").unwrap();
    let conn = rusqlite::Connection::open(home.path().join("checkpoints.db")).unwrap();
    conn.execute_batch(
        "CREATE TABLE app_settings (key TEXT PRIMARY KEY, value TEXT NOT NULL, updated_at TEXT NOT NULL);\
         CREATE TABLE users (id TEXT PRIMARY KEY, role TEXT NOT NULL);\
         INSERT INTO users VALUES ('member', 'member'), ('admin', 'admin');",
    )
    .unwrap();
    drop(conn);
    let proxy = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let proxy_address = proxy.local_addr().unwrap();
    let home_path = home.path().to_owned();
    let proxy_task = tokio::spawn(async move {
        axum::serve(
            proxy,
            Host::new("127.0.0.1:1".parse().unwrap())
                .unwrap()
                .with_home(home_path)
                .router(),
        )
        .await
        .unwrap()
    });
    for (authorization, expected) in [
        (String::new(), "401"),
        (
            format!("Authorization: Bearer {}\r\n", signed_token("member")),
            "403",
        ),
        (
            format!("Authorization: Bearer {}\r\n", signed_token("admin")),
            "200",
        ),
    ] {
        let mut connection = tokio::net::TcpStream::connect(proxy_address).await.unwrap();
        let request = format!(
            "PATCH /admin/timezone HTTP/1.1\r\nHost: localhost\r\n{authorization}Content-Type: application/json\r\nContent-Length: 18\r\nConnection: close\r\n\r\n{{\"timezone\":\"UTC\"}}"
        );
        connection.write_all(request.as_bytes()).await.unwrap();
        let mut response = String::new();
        connection.read_to_string(&mut response).await.unwrap();
        assert!(
            response.starts_with(&format!("HTTP/1.1 {expected}")),
            "{response}"
        );
    }
    proxy_task.abort();
}

#[test]
fn rejects_non_loopback_bridge() {
    assert!(Host::new("192.0.2.1:8080".parse().unwrap()).is_err());
    assert!(Host::new("127.0.0.1:0".parse().unwrap()).is_err());
}

#[tokio::test]
async fn discovery_preserves_upstream_authentication() {
    let upstream = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let address = upstream.local_addr().unwrap();
    let app = Router::new().route(
        "/protocol/capabilities",
        get(|| async { (StatusCode::UNAUTHORIZED, "unauthorized") }),
    );
    let upstream_task = tokio::spawn(async move {
        axum::serve(upstream, app).await.unwrap();
    });
    let proxy = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let proxy_address = proxy.local_addr().unwrap();
    let proxy_task = tokio::spawn(async move {
        axum::serve(proxy, Host::new(address).unwrap().router())
            .await
            .unwrap();
    });
    let mut connection = tokio::net::TcpStream::connect(proxy_address).await.unwrap();
    connection
        .write_all(
            b"GET /protocol/capabilities HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n",
        )
        .await
        .unwrap();
    let mut response = String::new();
    connection.read_to_string(&mut response).await.unwrap();
    assert!(response.starts_with("HTTP/1.1 401"));
    upstream_task.abort();
    proxy_task.abort();
}

#[tokio::test]
async fn discovery_reports_rust_only_after_upstream_success() {
    let upstream = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let address = upstream.local_addr().unwrap();
    let app = Router::new().route(
        "/protocol/capabilities",
        get(|| async {
            axum::Json(serde_json::json!({
                "protocol_version": "1",
                "backend": "python",
                "capabilities": []
            }))
        }),
    );
    let upstream_task = tokio::spawn(async move {
        axum::serve(upstream, app).await.unwrap();
    });
    let proxy = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let proxy_address = proxy.local_addr().unwrap();
    let proxy_task = tokio::spawn(async move {
        axum::serve(proxy, Host::new(address).unwrap().router())
            .await
            .unwrap();
    });
    let mut connection = tokio::net::TcpStream::connect(proxy_address).await.unwrap();
    connection
        .write_all(
            b"GET /protocol/capabilities HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n",
        )
        .await
        .unwrap();
    let mut response = String::new();
    connection.read_to_string(&mut response).await.unwrap();
    assert!(response.starts_with("HTTP/1.1 200"));
    assert!(response.contains(r#""backend":"rust""#));
    upstream_task.abort();
    proxy_task.abort();
}

#[tokio::test]
async fn liveness_does_not_depend_on_python() {
    let proxy = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let address = proxy.local_addr().unwrap();
    let task = tokio::spawn(async move {
        axum::serve(
            proxy,
            Host::new("127.0.0.1:1".parse().unwrap()).unwrap().router(),
        )
        .await
        .unwrap();
    });
    let mut connection = tokio::net::TcpStream::connect(address).await.unwrap();
    connection.write_all(b"GET /health/live HTTP/1.1\r\nHost: localhost\r\nX-Correlation-ID: test-123\r\nConnection: close\r\n\r\n").await.unwrap();
    let mut response = String::new();
    connection.read_to_string(&mut response).await.unwrap();
    assert!(response.starts_with("HTTP/1.1 200"));
    assert!(response.contains("x-correlation-id: test-123"));
    assert!(response.contains(r#""status":"live""#));
    task.abort();
}

async fn read_headers(stream: &mut tokio::net::TcpStream) -> Vec<u8> {
    let mut headers = Vec::new();
    while !headers.ends_with(b"\r\n\r\n") {
        headers.push(stream.read_u8().await.unwrap());
        assert!(headers.len() < 16 * 1024);
    }
    headers
}

#[tokio::test]
async fn websocket_upgrade_tunnels_bytes() {
    let upstream = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let address = upstream.local_addr().unwrap();
    let upstream_task = tokio::spawn(async move {
        let (mut stream, _) = upstream.accept().await.unwrap();
        read_headers(&mut stream).await;
        stream.write_all(b"HTTP/1.1 101 Switching Protocols\r\nConnection: upgrade\r\nUpgrade: websocket\r\n\r\n").await.unwrap();
        let mut data = [0; 4];
        stream.read_exact(&mut data).await.unwrap();
        stream.write_all(&data).await.unwrap();
    });
    let proxy = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let proxy_address = proxy.local_addr().unwrap();
    let proxy_task = tokio::spawn(async move {
        axum::serve(proxy, Host::new(address).unwrap().router())
            .await
            .unwrap();
    });
    let mut connection = tokio::net::TcpStream::connect(proxy_address).await.unwrap();
    connection.write_all(b"GET /terminal HTTP/1.1\r\nHost: localhost\r\nConnection: upgrade\r\nUpgrade: websocket\r\n\r\n").await.unwrap();
    let headers = read_headers(&mut connection).await;
    assert!(headers.starts_with(b"HTTP/1.1 101"));
    connection.write_all(b"ping").await.unwrap();
    let mut data = [0; 4];
    connection.read_exact(&mut data).await.unwrap();
    assert_eq!(&data, b"ping");
    upstream_task.await.unwrap();
    proxy_task.abort();
}

#[tokio::test]
async fn streams_response_before_upstream_finishes() {
    let upstream = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let address = upstream.local_addr().unwrap();
    let (finish, wait) = tokio::sync::oneshot::channel();
    let upstream_task = tokio::spawn(async move {
        let (mut stream, _) = upstream.accept().await.unwrap();
        read_headers(&mut stream).await;
        stream.write_all(b"HTTP/1.1 200 OK\r\nContent-Type: text/event-stream\r\nTransfer-Encoding: chunked\r\n\r\n9\r\ndata: a\n\n\r\n").await.unwrap();
        wait.await.unwrap();
        stream.write_all(b"0\r\n\r\n").await.unwrap();
    });
    let proxy = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let proxy_address = proxy.local_addr().unwrap();
    let proxy_task = tokio::spawn(async move {
        axum::serve(proxy, Host::new(address).unwrap().router())
            .await
            .unwrap();
    });
    let mut connection = tokio::net::TcpStream::connect(proxy_address).await.unwrap();
    connection
        .write_all(b"GET /stream HTTP/1.1\r\nHost: localhost\r\nConnection: close\r\n\r\n")
        .await
        .unwrap();
    read_headers(&mut connection).await;
    let mut received = Vec::new();
    while !received.ends_with(b"data: a\n\n") {
        received.push(
            tokio::time::timeout(std::time::Duration::from_secs(5), connection.read_u8())
                .await
                .unwrap()
                .unwrap(),
        );
        assert!(received.len() < 128);
    }
    finish.send(()).unwrap();
    upstream_task.await.unwrap();
    proxy_task.abort();
}

#[tokio::test]
async fn engine_inventory_uses_linked_contract_versions() {
    let upstream = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let address = upstream.local_addr().unwrap();
    let app = Router::new().route(
        "/protocol/capabilities",
        get(|| async {
            axum::Json(serde_json::json!({
                "protocol_version": "1", "backend": "python", "capabilities": []
            }))
        }),
    );
    let upstream_task = tokio::spawn(async move {
        axum::serve(upstream, app).await.unwrap();
    });
    let proxy = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let address_proxy = proxy.local_addr().unwrap();
    let home = home_with_admin();
    let home_path = home.path().to_owned();
    let proxy_task = tokio::spawn(async move {
        axum::serve(
            proxy,
            Host::new(address).unwrap().with_home(home_path).router(),
        )
        .await
        .unwrap();
    });
    let mut connection = tokio::net::TcpStream::connect(address_proxy).await.unwrap();
    let request = format!(
        "GET /protocol/engine/contracts HTTP/1.1\r\nHost: localhost\r\nAuthorization: Bearer {}\r\nConnection: close\r\n\r\n",
        signed_token("admin")
    );
    connection.write_all(request.as_bytes()).await.unwrap();
    let mut response = String::new();
    connection.read_to_string(&mut response).await.unwrap();
    assert!(response.starts_with("HTTP/1.1 200"));
    assert!(response.contains(r#""id":"chat""#));
    assert!(response.contains(r#""id":"storage""#));
    upstream_task.abort();
    proxy_task.abort();
}

#[tokio::test]
async fn engine_projection_requires_auth_and_uses_native_engine() {
    let upstream = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let address = upstream.local_addr().unwrap();
    let app = Router::new().route(
        "/protocol/capabilities",
        get(|headers: axum::http::HeaderMap| async move {
            if headers
                .get("authorization")
                .is_some_and(|v| v == "Bearer test")
            {
                (StatusCode::OK, axum::Json(serde_json::json!({
                    "protocol_version": "1", "backend": "python",
                    "capabilities": [{"id": "engine.context.project_byte_bounded",
                        "implemented": false, "installed": false, "configured": false, "authorized": true}]
                }))).into_response()
            } else {
                StatusCode::UNAUTHORIZED.into_response()
            }
        }),
    );
    let upstream_task = tokio::spawn(async move {
        axum::serve(upstream, app).await.unwrap();
    });
    let proxy = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let proxy_address = proxy.local_addr().unwrap();
    let home = home_with_admin();
    let home_path = home.path().to_owned();
    let proxy_task = tokio::spawn(async move {
        axum::serve(
            proxy,
            Host::new(address).unwrap().with_home(home_path).router(),
        )
        .await
        .unwrap();
    });
    let body = r#"{"chat":{"contract_version":1,"model":"test","messages":[{"role":"user","content":"oi"}]},"budget":{"window_tokens":1024,"reserved_output_tokens":128}}"#;
    for (authorized, expected) in [(false, "HTTP/1.1 401"), (true, "HTTP/1.1 200")] {
        let mut connection = tokio::net::TcpStream::connect(proxy_address).await.unwrap();
        let authorization = if authorized {
            format!("Authorization: Bearer {}\r\n", signed_token("member"))
        } else {
            String::new()
        };
        let request = format!(
            "POST /protocol/engine/context/project-byte-bounded HTTP/1.1\r\nHost: localhost\r\n{authorization}Content-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",
            body.len()
        );
        connection.write_all(request.as_bytes()).await.unwrap();
        let mut response = String::new();
        connection.read_to_string(&mut response).await.unwrap();
        assert!(response.starts_with(expected), "{response}");
        if authorized {
            assert!(response.contains("\"projection\""));
            assert!(response.contains("\"retained_indices\":[0]"));
        }
    }
    upstream_task.abort();
    proxy_task.abort();
}

#[tokio::test]
async fn engine_chat_stream_translates_provider_deltas() {
    let upstream = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let upstream_address = upstream.local_addr().unwrap();
    let app = Router::new()
        .route("/protocol/capabilities", get(|| async { axum::Json(serde_json::json!({ "protocol_version": "1", "backend": "python", "capabilities": [{"id": "engine.chat.stream", "implemented": false, "installed": false, "configured": false, "authorized": true}] })) }))
        .route(
            "/v1/chat/completions",
            axum::routing::post(|| async {
                (
                    [("content-type", "text/event-stream")],
                    "data: {\"id\":\"test\",\"object\":\"chat.completion.chunk\",\"created\":1,\"model\":\"test\",\"choices\":[{\"index\":0,\"delta\":{\"content\":\"Olá\"},\"finish_reason\":null}]}\n\ndata: {\"id\":\"test\",\"object\":\"chat.completion.chunk\",\"created\":1,\"model\":\"test\",\"choices\":[{\"index\":0,\"delta\":{},\"finish_reason\":\"stop\"}]}\n\ndata: [DONE]\n\n",
                )
            }),
        );
    let upstream_task = tokio::spawn(async move {
        axum::serve(upstream, app).await.unwrap();
    });
    let proxy = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let proxy_address = proxy.local_addr().unwrap();
    let home = home_with_admin();
    let home_path = home.path().to_owned();
    let proxy_task = tokio::spawn(async move {
        axum::serve(
            proxy,
            Host::new(upstream_address)
                .unwrap()
                .with_home(home_path)
                .with_provider(
                    format!("http://{upstream_address}/v1"),
                    "test".into(),
                    Some("fixture-key".into()),
                )
                .unwrap()
                .router(),
        )
        .await
        .unwrap();
    });
    let body = serde_json::json!({
        "base_url": format!("http://{upstream_address}/v1"),
        "chat": {"contract_version": 1, "model": "test", "messages": [{"role": "user", "content": "oi"}]}
    }).to_string();
    let original: serde_json::Value = serde_json::from_str(&body).unwrap();
    let mut wrong_url = original.clone();
    wrong_url["base_url"] = "https://attacker.example/v1".into();
    let mut wrong_model = original.clone();
    wrong_model["chat"]["model"] = "other-model".into();
    let mut injected_key = original;
    injected_key["api_key"] = "injected".into();
    for (mutated, expected) in [
        (wrong_url.to_string(), "HTTP/1.1 403"),
        (wrong_model.to_string(), "HTTP/1.1 403"),
        (injected_key.to_string(), "HTTP/1.1 400"),
    ] {
        let mut connection = tokio::net::TcpStream::connect(proxy_address).await.unwrap();
        let request = format!(
            "POST /protocol/engine/chat/stream HTTP/1.1\r\nHost: localhost\r\nAuthorization: Bearer {}\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{mutated}",
            signed_token("admin"),
            mutated.len()
        );
        connection.write_all(request.as_bytes()).await.unwrap();
        let mut response = String::new();
        connection.read_to_string(&mut response).await.unwrap();
        assert!(response.starts_with(expected), "{response}");
    }
    let mut connection = tokio::net::TcpStream::connect(proxy_address).await.unwrap();
    let request = format!(
        "POST /protocol/engine/chat/stream HTTP/1.1\r\nHost: localhost\r\nAuthorization: Bearer {}\r\nContent-Type: application/json\r\nContent-Length: {}\r\nConnection: close\r\n\r\n{body}",
        signed_token("admin"),
        body.len()
    );
    connection.write_all(request.as_bytes()).await.unwrap();
    let mut response = String::new();
    connection.read_to_string(&mut response).await.unwrap();
    assert!(response.starts_with("HTTP/1.1 200"), "{response}");
    assert!(response.contains("Olá"), "{response}");
    assert!(response.contains(r#""seq":1"#), "{response}");
    assert!(response.contains(r#""event_id":"#), "{response}");
    upstream_task.abort();
    proxy_task.abort();
}

#[tokio::test]
async fn private_bridge_replaces_client_supplied_credentials() {
    let upstream = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let address = upstream.local_addr().unwrap();
    let app = Router::new().route(
        "/probe",
        get(|headers: axum::http::HeaderMap| async move {
            let valid = headers.get("x-vectora-rust-bridge").unwrap() == "private-token"
                && !headers.contains_key("x-vectora-desktop-host");
            if valid {
                StatusCode::OK
            } else {
                StatusCode::FORBIDDEN
            }
        }),
    );
    let upstream_task = tokio::spawn(async move {
        axum::serve(upstream, app).await.unwrap();
    });
    let proxy = TcpListener::bind("127.0.0.1:0").await.unwrap();
    let proxy_address = proxy.local_addr().unwrap();
    let proxy_task = tokio::spawn(async move {
        axum::serve(
            proxy,
            Host::new(address)
                .unwrap()
                .with_bridge_token("private-token".into())
                .router(),
        )
        .await
        .unwrap();
    });
    let mut connection = tokio::net::TcpStream::connect(proxy_address).await.unwrap();
    connection.write_all(b"GET /probe HTTP/1.1\r\nHost: localhost\r\nx-vectora-rust-bridge: attacker\r\nx-vectora-desktop-host: attacker\r\nConnection: close\r\n\r\n").await.unwrap();
    let mut response = String::new();
    connection.read_to_string(&mut response).await.unwrap();
    assert!(response.starts_with("HTTP/1.1 200"));
    upstream_task.abort();
    proxy_task.abort();
}
