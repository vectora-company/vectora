//! Módulo `sandbox` do backend Rust do Vectora.
//!
//! Execução isolada e permissões de comando.
//!
//! Espelha o módulo Python `backend/sandbox/`. Capacidade com dono
//! Python continua terceirizada pela ponte até esta crate amadurecer
//! e passar na conformidade; aí o dono vira Rust e o módulo Python
//! correspondente é excluído no mesmo PR.

use vectora_core::{Capability, ModuleDescriptor};

pub use vectora_engine::workspace_sandbox;

/// Descritor do módulo para o registro do núcleo.
pub const MODULE: ModuleDescriptor = ModuleDescriptor {
    name: "sandbox",
    crate_name: Some("vectora-sandbox"),
    capabilities: &[
        Capability::rust("sandbox.workspace", 1),
        Capability::python("sandbox.execution", 1),
        Capability::python("sandbox.permissions", 1),
    ],
};

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn descriptor_is_consistent() {
        assert_eq!(MODULE.name, "sandbox");
        assert!(!MODULE.capabilities.is_empty());
        for capability in MODULE.capabilities {
            assert!(capability.id.starts_with("sandbox."));
            assert_eq!(MODULE.owner_of(capability.id), Some(capability.owner));
        }
    }
}
