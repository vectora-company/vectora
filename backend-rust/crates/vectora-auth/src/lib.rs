//! Módulo `auth` do backend Rust do Vectora.
//!
//! Login, token, OAuth, RBAC e secrets.
//!
//! Espelha o módulo Python `backend/auth/`. Capacidade com dono
//! Python continua terceirizada pela ponte até esta crate amadurecer
//! e passar na conformidade; aí o dono vira Rust e o módulo Python
//! correspondente é excluído no mesmo PR.

use vectora_core::{Capability, ModuleDescriptor};


/// Descritor do módulo para o registro do núcleo.
pub const MODULE: ModuleDescriptor = ModuleDescriptor {
    name: "auth",
    crate_name: Some("vectora-auth"),
    capabilities: &[
        Capability::python("auth.oauth-states", 1),
        Capability::python("auth.session", 1),
        Capability::python("auth.rbac", 1),
        Capability::python("auth.secrets", 1),
    ],
};

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn descriptor_is_consistent() {
        assert_eq!(MODULE.name, "auth");
        assert!(!MODULE.capabilities.is_empty());
        for capability in MODULE.capabilities {
            assert!(capability.id.starts_with("auth."));
            assert_eq!(MODULE.owner_of(capability.id), Some(capability.owner));
        }
    }
}
