//! Módulo `tools` do backend Rust do Vectora.
//!
//! Registro de tools, policy e execução.
//!
//! Espelha o módulo Python `backend/tools/`. Capacidade com dono
//! Python continua terceirizada pela ponte até esta crate amadurecer
//! e passar na conformidade; aí o dono vira Rust e o módulo Python
//! correspondente é excluído no mesmo PR.

use vectora_core::{Capability, ModuleDescriptor};


/// Descritor do módulo para o registro do núcleo.
pub const MODULE: ModuleDescriptor = ModuleDescriptor {
    name: "tools",
    crate_name: Some("vectora-tools"),
    capabilities: &[
        Capability::rust("tools.policy", 1),
        Capability::python("tools.classification", 1),
        Capability::python("tools.execution", 1),
    ],
};

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn descriptor_is_consistent() {
        assert_eq!(MODULE.name, "tools");
        assert!(!MODULE.capabilities.is_empty());
        for capability in MODULE.capabilities {
            assert!(capability.id.starts_with("tools."));
            assert_eq!(MODULE.owner_of(capability.id), Some(capability.owner));
        }
    }
}
