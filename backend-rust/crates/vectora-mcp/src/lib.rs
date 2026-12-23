//! Módulo `mcp` do backend Rust do Vectora.
//!
//! Clientes MCP, skills e plugins.
//!
//! Espelha o módulo Python `backend/mcp/`. Capacidade com dono
//! Python continua terceirizada pela ponte até esta crate amadurecer
//! e passar na conformidade; aí o dono vira Rust e o módulo Python
//! correspondente é excluído no mesmo PR.

use vectora_core::{Capability, ModuleDescriptor};

pub use vectora_engine::{mcp, skills};

/// Descritor do módulo para o registro do núcleo.
pub const MODULE: ModuleDescriptor = ModuleDescriptor {
    name: "mcp",
    crate_name: Some("vectora-mcp"),
    capabilities: &[
        Capability::rust("mcp.skills-parse", 1),
        Capability::python("mcp.clients", 1),
        Capability::python("mcp.plugins", 1),
    ],
};

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn descriptor_is_consistent() {
        assert_eq!(MODULE.name, "mcp");
        assert!(!MODULE.capabilities.is_empty());
        for capability in MODULE.capabilities {
            assert!(capability.id.starts_with("mcp."));
            assert_eq!(MODULE.owner_of(capability.id), Some(capability.owner));
        }
    }
}
