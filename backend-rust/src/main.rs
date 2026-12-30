use std::{env, error::Error, net::SocketAddr, process::Child, time::Duration};

use axum::response::IntoResponse;
use vectora_backend::{Host, engine};

struct Bridge(Child);

impl Drop for Bridge {
    fn drop(&mut self) {
        #[cfg(unix)]
        {
            // Permite que o Python encerre seus sidecars antes do fallback forçado.
            // SAFETY: o PID pertence ao filho que este processo iniciou.
            unsafe {
                libc::kill(self.0.id() as libc::pid_t, libc::SIGTERM);
            }
            for _ in 0..50 {
                if self.0.try_wait().ok().flatten().is_some() {
                    return;
                }
                std::thread::sleep(Duration::from_millis(100));
            }
        }
        let _ = self.0.kill();
        let _ = self.0.wait();
    }
}

async fn shutdown() {
    #[cfg(unix)]
    {
        use tokio::signal::unix::{SignalKind, signal};
        if let Ok(mut term) = signal(SignalKind::terminate()) {
            tokio::select! {
                _ = tokio::signal::ctrl_c() => {},
                _ = term.recv() => {},
            }
            return;
        }
    }
    let _ = tokio::signal::ctrl_c().await;
}

#[tokio::main]
async fn main() -> Result<(), Box<dyn Error>> {
    let desktop = env::args().any(|arg| arg == "--desktop");
    // O schema de produto é aplicado pelo Rust no boot, antes da ponte.
    if let Ok(home) = vectora_backend::product_home() {
        let _ = vectora_backend::apply_product_schema(&home);
    }
    let mut bridge = None;
    let (listen, upstream, token) = if desktop {
        let port: u16 = env::var("VECTORA_PORT")?.parse()?;
        let listen = SocketAddr::from(([127, 0, 0, 1], port));
        let reserve = loop {
            let socket = std::net::TcpListener::bind(("127.0.0.1", 0))?;
            if socket.local_addr()?.port() != port {
                break socket;
            }
        };
        let upstream = reserve.local_addr()?;
        let token = uuid::Uuid::new_v4().to_string() + &uuid::Uuid::new_v4().to_string();
        let python = env::current_exe()?
            .parent()
            .ok_or("Missing executable directory")?
            .join(if cfg!(windows) {
                "vectora.exe"
            } else {
                "vectora"
            });
        drop(reserve);
        bridge = Some(Bridge(
            std::process::Command::new(python)
                .args([
                    "start",
                    "--headless",
                    "--port",
                    &upstream.port().to_string(),
                ])
                .env("VECTORA_RUST_BRIDGE", "1")
                .env("VECTORA_RUST_BRIDGE_TOKEN", &token)
                .env("VECTORA_DESKTOP", "1")
                .spawn()?,
        ));
        (listen, upstream, Some(token))
    } else {
        (
            env::var("VECTORA_RUST_LISTEN")?.parse()?,
            env::var("VECTORA_PYTHON_BRIDGE")?.parse()?,
            None,
        )
    };
    if !listen.ip().is_loopback() {
        return Err("Host must listen on loopback".into());
    }
    let mut host = Host::new(upstream)?;
    if let Some(token) = token {
        host = host.with_bridge_token(token);
    }
    match (
        env::var("VECTORA_ENGINE_PROVIDER_BASE_URL").ok(),
        env::var("VECTORA_ENGINE_PROVIDER_MODEL").ok(),
    ) {
        (Some(url), Some(model)) => {
            host =
                host.with_provider(url, model, env::var("VECTORA_ENGINE_PROVIDER_API_KEY").ok())?;
        }
        (None, None) => {
            // Sem override do operador, o destino vem das configurações
            // do produto (provider/modelo ativos escolhidos pelo usuário).
            if let Ok(home) = vectora_backend::product_home()
                && let Some(config) = vectora_backend::provider_config(&home)
            {
                host = host.with_provider(config.base_url, config.model, config.api_key)?;
            }
        }
        _ => return Err("Configure both provider URL and model".into()),
    }
    let router = if desktop {
        let token = env::var("VECTORA_LAUNCH_TOKEN")?;
        if token.len() < 32 {
            return Err("Desktop launch token is invalid".into());
        }
        host.router().layer(axum::middleware::from_fn(
            move |request: axum::extract::Request, next: axum::middleware::Next| {
                let valid = request
                    .headers()
                    .get("x-vectora-desktop-host")
                    .and_then(|value| value.to_str().ok())
                    == Some(token.as_str());
                async move {
                    if valid {
                        next.run(request).await
                    } else {
                        axum::http::StatusCode::FORBIDDEN.into_response()
                    }
                }
            },
        ))
    } else {
        host.router()
    };
    let listener = tokio::net::TcpListener::bind(listen).await?;
    eprintln!(
        "Vectora Rust host listening on {} (Engine {})",
        listener.local_addr()?,
        engine::VERSION
    );
    let server = async move {
        axum::serve(listener, router)
            .with_graceful_shutdown(shutdown())
            .await
    };
    tokio::pin!(server);
    let mut tick = tokio::time::interval(Duration::from_secs(1));
    loop {
        tokio::select! {
            result = &mut server => { result?; break; }
            _ = tick.tick(), if bridge.is_some() => {
                if let Some(child) = bridge.as_mut()
                    && child.0.try_wait()?.is_some()
                {
                    return Err("Python bridge exited unexpectedly".into());
                }
            }
        }
    }
    drop(bridge);
    Ok(())
}
