//! Módulo `settings` do backend Rust do Vectora.
//!
//! Preferências, flags e raízes seguras.
//!
//! Espelha o módulo Python `backend/settings/`. Capacidade com dono
//! Python continua terceirizada pela ponte até esta crate amadurecer
//! e passar na conformidade; aí o dono vira Rust e o módulo Python
//! correspondente é excluído no mesmo PR.

use vectora_core::{Capability, ModuleDescriptor};


/// Descritor do módulo para o registro do núcleo.
pub const MODULE: ModuleDescriptor = ModuleDescriptor {
    name: "settings",
    crate_name: Some("vectora-settings"),
    capabilities: &[
        Capability::rust("settings.preferences", 1),
        Capability::rust("settings.safe-roots", 1),
        Capability::rust("settings.transfer", 1),
        Capability::python("settings.workspace-overrides", 1),
        Capability::python("settings.provider-credentials", 1),
    ],
};

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn descriptor_is_consistent() {
        assert_eq!(MODULE.name, "settings");
        assert!(!MODULE.capabilities.is_empty());
        for capability in MODULE.capabilities {
            assert!(capability.id.starts_with("settings."));
            assert_eq!(MODULE.owner_of(capability.id), Some(capability.owner));
        }
    }
}
