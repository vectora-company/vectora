//! Módulo `identity` do backend Rust do Vectora.
//!
//! Usuário local, conta Vectora e sessão.
//!
//! Espelha o módulo Python `backend/identity/`. Capacidade com dono
//! Python continua terceirizada pela ponte até esta crate amadurecer
//! e passar na conformidade; aí o dono vira Rust e o módulo Python
//! correspondente é excluído no mesmo PR.

use vectora_core::{Capability, ModuleDescriptor};


/// Descritor do módulo para o registro do núcleo.
pub const MODULE: ModuleDescriptor = ModuleDescriptor {
    name: "identity",
    crate_name: Some("vectora-identity"),
    capabilities: &[
        Capability::python("identity.local-user", 1),
        Capability::python("identity.vectora-account", 1),
    ],
};

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn descriptor_is_consistent() {
        assert_eq!(MODULE.name, "identity");
        assert!(!MODULE.capabilities.is_empty());
        for capability in MODULE.capabilities {
            assert!(capability.id.starts_with("identity."));
            assert_eq!(MODULE.owner_of(capability.id), Some(capability.owner));
        }
    }
}
