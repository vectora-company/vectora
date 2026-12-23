//! Módulo `integrations` do backend Rust do Vectora.
//!
//! GitHub, GitLab e conectores externos.
//!
//! Espelha o módulo Python `backend/integrations/`. Capacidade com dono
//! Python continua terceirizada pela ponte até esta crate amadurecer
//! e passar na conformidade; aí o dono vira Rust e o módulo Python
//! correspondente é excluído no mesmo PR.

use vectora_core::{Capability, ModuleDescriptor};


/// Descritor do módulo para o registro do núcleo.
pub const MODULE: ModuleDescriptor = ModuleDescriptor {
    name: "integrations",
    crate_name: Some("vectora-integrations"),
    capabilities: &[
        Capability::python("integrations.github", 1),
        Capability::python("integrations.gitlab", 1),
        Capability::python("integrations.connectors", 1),
    ],
};

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn descriptor_is_consistent() {
        assert_eq!(MODULE.name, "integrations");
        assert!(!MODULE.capabilities.is_empty());
        for capability in MODULE.capabilities {
            assert!(capability.id.starts_with("integrations."));
            assert_eq!(MODULE.owner_of(capability.id), Some(capability.owner));
        }
    }
}
