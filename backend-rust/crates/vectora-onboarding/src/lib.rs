//! Módulo `onboarding` do backend Rust do Vectora.
//!
//! Setup inicial, licença, telemetria e extensões.
//!
//! Espelha o módulo Python `backend/onboarding/`. Capacidade com dono
//! Python continua terceirizada pela ponte até esta crate amadurecer
//! e passar na conformidade; aí o dono vira Rust e o módulo Python
//! correspondente é excluído no mesmo PR.

use vectora_core::{Capability, ModuleDescriptor};


/// Descritor do módulo para o registro do núcleo.
pub const MODULE: ModuleDescriptor = ModuleDescriptor {
    name: "onboarding",
    crate_name: Some("vectora-onboarding"),
    capabilities: &[
        Capability::python("onboarding.setup", 1),
        Capability::python("onboarding.license", 1),
        Capability::python("onboarding.telemetry", 1),
    ],
};

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn descriptor_is_consistent() {
        assert_eq!(MODULE.name, "onboarding");
        assert!(!MODULE.capabilities.is_empty());
        for capability in MODULE.capabilities {
            assert!(capability.id.starts_with("onboarding."));
            assert_eq!(MODULE.owner_of(capability.id), Some(capability.owner));
        }
    }
}
