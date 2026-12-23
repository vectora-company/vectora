//! Núcleo do backend Rust do Vectora.
//!
//! Dono do registro de módulos e capacidades: cada módulo do produto
//! (o mesmo recorte dos módulos compactos do backend Python) declara
//! suas capacidades e quem é o dono atual de cada uma, Rust ou Python.
//! O host resolve o dono no registro; quando uma crate amadurece e
//! passa na conformidade contra o módulo Python, o dono vira Rust e o
//! módulo Python correspondente é excluído no mesmo PR.
//!
//! Só o núcleo depende da Engine diretamente em nome do produto; as
//! crates de módulo consomem a Engine através daqui ou, no caso de
//! modelos/providers, pela fachada única de `vectora-models`.

use serde::Serialize;

/// A Engine compartilhada, reexportada pelo núcleo.
pub use vectora_engine as engine;

/// Quem executa uma capacidade hoje.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
#[serde(rename_all = "lowercase")]
pub enum Owner {
    Rust,
    Python,
}

/// Uma capacidade declarada por um módulo, com dono e contrato.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
pub struct Capability {
    pub id: &'static str,
    pub owner: Owner,
    /// Versão do contrato entre host, crate e módulo Python.
    pub contract_version: u32,
}

impl Capability {
    pub const fn rust(id: &'static str, contract_version: u32) -> Self {
        Self { id, owner: Owner::Rust, contract_version }
    }

    pub const fn python(id: &'static str, contract_version: u32) -> Self {
        Self { id, owner: Owner::Python, contract_version }
    }
}

/// Descritor de um módulo do produto, espelhando o módulo Python.
#[derive(Clone, Copy, Debug, PartialEq, Eq, Serialize)]
pub struct ModuleDescriptor {
    pub name: &'static str,
    /// Crate Rust correspondente, quando já existe.
    pub crate_name: Option<&'static str>,
    pub capabilities: &'static [Capability],
}

impl ModuleDescriptor {
    pub fn owner_of(&self, capability_id: &str) -> Option<Owner> {
        self.capabilities
            .iter()
            .find(|capability| capability.id == capability_id)
            .map(|capability| capability.owner)
    }

    pub fn python_capabilities(&self) -> impl Iterator<Item = &Capability> {
        self.capabilities
            .iter()
            .filter(|capability| capability.owner == Owner::Python)
    }
}

/// Registro de módulos montado pelo host a partir das crates presentes.
#[derive(Clone, Debug, Default)]
pub struct Registry {
    modules: Vec<ModuleDescriptor>,
}

#[derive(Debug, PartialEq, Eq)]
pub enum RegistryError {
    DuplicateModule(&'static str),
    DuplicateCapability { module: &'static str, capability: &'static str },
}

impl std::fmt::Display for RegistryError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            Self::DuplicateModule(name) => write!(f, "módulo duplicado no registro: {name}"),
            Self::DuplicateCapability { module, capability } => {
                write!(f, "capacidade duplicada em {module}: {capability}")
            }
        }
    }
}

impl std::error::Error for RegistryError {}

impl Registry {
    pub fn new(modules: Vec<ModuleDescriptor>) -> Result<Self, RegistryError> {
        for (index, module) in modules.iter().enumerate() {
            if modules[..index].iter().any(|other| other.name == module.name) {
                return Err(RegistryError::DuplicateModule(module.name));
            }
            for (cap_index, capability) in module.capabilities.iter().enumerate() {
                if module.capabilities[..cap_index]
                    .iter()
                    .any(|other| other.id == capability.id)
                {
                    return Err(RegistryError::DuplicateCapability {
                        module: module.name,
                        capability: capability.id,
                    });
                }
            }
        }
        Ok(Self { modules })
    }

    pub fn modules(&self) -> &[ModuleDescriptor] {
        &self.modules
    }

    pub fn module(&self, name: &str) -> Option<&ModuleDescriptor> {
        self.modules.iter().find(|module| module.name == name)
    }

    /// Capacidades ainda terceirizadas ao Python, por módulo.
    pub fn outsourced(&self) -> Vec<(&'static str, &'static str)> {
        self.modules
            .iter()
            .flat_map(|module| {
                module
                    .python_capabilities()
                    .map(move |capability| (module.name, capability.id))
            })
            .collect()
    }
}

/// Descritor do próprio núcleo.
pub const MODULE: ModuleDescriptor = ModuleDescriptor {
    name: "core",
    crate_name: Some("vectora-core"),
    capabilities: &[
        Capability::rust("core.module-registry", 1),
        Capability::rust("core.engine-contracts", 1),
        Capability::python("core.product-config", 1),
    ],
};

#[cfg(test)]
mod tests {
    use super::*;

    #[test]
    fn registry_rejects_duplicates() {
        assert_eq!(
            Registry::new(vec![MODULE, MODULE]).unwrap_err(),
            RegistryError::DuplicateModule("core")
        );
    }

    #[test]
    fn outsourced_lists_python_capabilities() {
        let registry = Registry::new(vec![MODULE]).unwrap();
        assert_eq!(registry.outsourced(), vec![("core", "core.product-config")]);
        assert_eq!(MODULE.owner_of("core.module-registry"), Some(Owner::Rust));
        assert_eq!(MODULE.owner_of("core.inexistente"), None);
    }
}
