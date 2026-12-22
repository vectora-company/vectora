//! Portable transfer envelope. Storage authorization belongs to the host.
use base64::{Engine as _, engine::general_purpose::STANDARD};
use ring::{
    aead, digest, pbkdf2,
    rand::{SecureRandom, SystemRandom},
};
use serde_json::{Value, json};
use std::num::NonZeroU32;

const MAX_BYTES: usize = 32 * 1024 * 1024;
const SCHEMAS: [&str; 4] = [
    include_str!("../../config.schema.json"),
    include_str!("../../users.schema.json"),
    include_str!("../../data.schema.json"),
    include_str!("../../envelope.schema.json"),
];

#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Kind {
    Config,
    Users,
    Data,
}
impl Kind {
    fn name(self) -> &'static str {
        match self {
            Self::Config => "config",
            Self::Users => "users",
            Self::Data => "data",
        }
    }
    fn index(self) -> usize {
        match self {
            Self::Config => 0,
            Self::Users => 1,
            Self::Data => 2,
        }
    }
}
pub type Result<T> = std::result::Result<T, &'static str>;

// JSON objects with duplicate keys are ambiguous across parsers.
struct StrictValue(Value);
impl<'de> serde::Deserialize<'de> for StrictValue {
    fn deserialize<D: serde::Deserializer<'de>>(
        deserializer: D,
    ) -> std::result::Result<Self, D::Error> {
        use serde::de::{Error, MapAccess, SeqAccess, Visitor};
        use std::fmt;
        struct StrictVisitor;
        impl<'de> Visitor<'de> for StrictVisitor {
            type Value = StrictValue;
            fn expecting(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
                f.write_str("JSON sem chaves duplicadas")
            }
            fn visit_bool<E: Error>(self, v: bool) -> std::result::Result<Self::Value, E> {
                Ok(StrictValue(v.into()))
            }
            fn visit_i64<E: Error>(self, v: i64) -> std::result::Result<Self::Value, E> {
                Ok(StrictValue(v.into()))
            }
            fn visit_u64<E: Error>(self, v: u64) -> std::result::Result<Self::Value, E> {
                Ok(StrictValue(v.into()))
            }
            fn visit_f64<E: Error>(self, v: f64) -> std::result::Result<Self::Value, E> {
                serde_json::Number::from_f64(v)
                    .map(|n| StrictValue(Value::Number(n)))
                    .ok_or_else(|| E::custom("número inválido"))
            }
            fn visit_str<E: Error>(self, v: &str) -> std::result::Result<Self::Value, E> {
                Ok(StrictValue(v.into()))
            }
            fn visit_string<E: Error>(self, v: String) -> std::result::Result<Self::Value, E> {
                Ok(StrictValue(v.into()))
            }
            fn visit_unit<E: Error>(self) -> std::result::Result<Self::Value, E> {
                Ok(StrictValue(Value::Null))
            }
            fn visit_seq<A: SeqAccess<'de>>(
                self,
                mut seq: A,
            ) -> std::result::Result<Self::Value, A::Error> {
                let mut values = Vec::new();
                while let Some(StrictValue(value)) = seq.next_element()? {
                    values.push(value);
                }
                Ok(StrictValue(Value::Array(values)))
            }
            fn visit_map<A: MapAccess<'de>>(
                self,
                mut map: A,
            ) -> std::result::Result<Self::Value, A::Error> {
                let mut values = serde_json::Map::new();
                while let Some((key, StrictValue(value))) =
                    map.next_entry::<String, StrictValue>()?
                {
                    if values.insert(key, value).is_some() {
                        return Err(A::Error::custom("chave duplicada"));
                    }
                }
                Ok(StrictValue(Value::Object(values)))
            }
        }
        deserializer.deserialize_any(StrictVisitor)
    }
}
fn parse(bytes: &[u8]) -> Result<Value> {
    serde_json::from_slice::<StrictValue>(bytes)
        .map(|value| value.0)
        .map_err(|_| "JSON inválido")
}

fn validate(index: usize, value: &Value) -> Result<()> {
    use std::sync::OnceLock;
    static VALIDATORS: [OnceLock<jsonschema::Validator>; 4] = [
        OnceLock::new(),
        OnceLock::new(),
        OnceLock::new(),
        OnceLock::new(),
    ];
    let validator = VALIDATORS[index].get_or_init(|| {
        let schema: Value =
            serde_json::from_str(SCHEMAS[index]).expect("schema incorporado inválido");
        jsonschema::validator_for(&schema).expect("schema incorporado inválido")
    });
    if validator.is_valid(value) {
        Ok(())
    } else {
        Err("contrato inválido")
    }
}
fn count(kind: Kind, payload: &Value) -> Result<usize> {
    match kind {
        Kind::Config => payload
            .as_object()
            .map(|o| o.values().filter(|v| !v.is_null()).count()),
        Kind::Users => payload["users"].as_array().map(Vec::len),
        Kind::Data => payload["records"].as_array().map(Vec::len),
    }
    .ok_or("conteúdo inválido")
}
fn sha256(bytes: &[u8]) -> String {
    digest::digest(&digest::SHA256, bytes)
        .as_ref()
        .iter()
        .map(|b| format!("{b:02x}"))
        .collect()
}
fn key(password: &str, salt: &[u8]) -> Result<aead::LessSafeKey> {
    if password.len() < 12 || salt.len() != 16 {
        return Err("senha ou salt inválido");
    }
    let mut out = [0u8; 32];
    pbkdf2::derive(
        pbkdf2::PBKDF2_HMAC_SHA256,
        NonZeroU32::new(600_000).unwrap(),
        salt,
        password.as_bytes(),
        &mut out,
    );
    let key = aead::UnboundKey::new(&aead::AES_256_GCM, &out).map_err(|_| "chave inválida")?;
    out.fill(0);
    Ok(aead::LessSafeKey::new(key))
}
fn aad(kind: Kind) -> Vec<u8> {
    format!("vectora-transfer:1:1:{}", kind.name()).into_bytes()
}
fn decode(s: &str) -> Result<Vec<u8>> {
    STANDARD.decode(s).map_err(|_| "base64 inválido")
}
fn nonce(bytes: &[u8]) -> Result<aead::Nonce> {
    let bytes: [u8; 12] = bytes.try_into().map_err(|_| "nonce inválido")?;
    Ok(aead::Nonce::assume_unique_for_key(bytes))
}
fn pack(kind: Kind, payload: &Value) -> Result<Vec<u8>> {
    let values: Vec<Value> = match kind {
        Kind::Config => payload
            .as_object()
            .ok_or("config inválida")?
            .iter()
            .filter(|(_, value)| !value.is_null())
            .map(|(key, value)| json!({key: value}))
            .collect(),
        Kind::Users => payload["users"]
            .as_array()
            .ok_or("usuários inválidos")?
            .clone(),
        Kind::Data => payload["records"]
            .as_array()
            .ok_or("dados inválidos")?
            .clone(),
    };
    let mut entries = Vec::new();
    for value in values {
        let bytes = serde_json::to_vec(&value).map_err(|_| "JSON inválido")?;
        entries.push(json!({"sha256": sha256(&bytes), "data": STANDARD.encode(bytes)}));
    }
    serde_json::to_vec(&json!({"entries": entries})).map_err(|_| "JSON inválido")
}

fn unpack(kind: Kind, bytes: &[u8]) -> Result<Value> {
    let manifest: Value = parse(bytes)?;
    if manifest.as_object().is_none_or(|o| o.len() != 1) {
        return Err("manifesto inválido");
    }
    let entries = manifest["entries"].as_array().ok_or("entradas inválidas")?;
    if entries.len() > 10000 {
        return Err("entradas em excesso");
    }
    let mut values = Vec::new();
    for entry in entries {
        if entry.as_object().is_none_or(|o| o.len() != 2) {
            return Err("entrada inválida");
        }
        let bytes = decode(entry["data"].as_str().ok_or("entrada inválida")?)?;
        if sha256(&bytes) != entry["sha256"].as_str().ok_or("hash inválido")? {
            return Err("hash inválido");
        }
        values.push(parse(&bytes)?);
    }
    match kind {
        Kind::Config => {
            let mut result = serde_json::Map::new();
            for value in values {
                let fields = value
                    .as_object()
                    .filter(|o| o.len() == 1)
                    .ok_or("campo inválido")?;
                for (key, value) in fields {
                    if result.insert(key.clone(), value.clone()).is_some() {
                        return Err("campo duplicado");
                    }
                }
            }
            Ok(Value::Object(result))
        }
        Kind::Users => Ok(json!({"users": values})),
        Kind::Data => Ok(json!({"records": values})),
    }
}

pub fn export(
    kind: Kind,
    payload: &Value,
    password: Option<&str>,
    app_version: &str,
) -> Result<Vec<u8>> {
    validate(kind.index(), payload)?;
    if kind == Kind::Users && password.is_none() {
        return Err("usuários exigem criptografia");
    }
    let mut body = pack(kind, payload)?;
    let mut salt = Vec::new();
    let mut iv = Vec::new();
    if let Some(password) = password {
        salt.resize(16, 0);
        iv.resize(12, 0);
        SystemRandom::new()
            .fill(&mut salt)
            .map_err(|_| "entropia indisponível")?;
        SystemRandom::new()
            .fill(&mut iv)
            .map_err(|_| "entropia indisponível")?;
        key(password, &salt)?
            .seal_in_place_append_tag(nonce(&iv)?, aead::Aad::from(aad(kind)), &mut body)
            .map_err(|_| "falha na criptografia")?;
    }
    let env = json!({
        "kind": kind.name(), "format_version": 1, "schema_version": 1,
        "application_version": app_version,
        "encryption": if password.is_some() { "pbkdf2-aes256gcm" } else { "none" },
        "salt": STANDARD.encode(salt), "nonce": STANDARD.encode(iv),
        "count": count(kind, payload)?, "sha256": sha256(&body), "payload": STANDARD.encode(body)
    });
    validate(3, &env)?;
    let bytes = serde_json::to_vec(&env).map_err(|_| "JSON inválido")?;
    if bytes.len() > MAX_BYTES {
        return Err("arquivo excede o limite");
    }
    Ok(bytes)
}
pub fn inspect(bytes: &[u8], kind: Kind, password: Option<&str>) -> Result<Value> {
    if bytes.len() > MAX_BYTES {
        return Err("arquivo excede o limite");
    }
    let env: Value = parse(bytes)?;
    validate(3, &env)?;
    if env["kind"] != kind.name() {
        return Err("tipo incompatível");
    }
    let field = |name: &str| env[name].as_str().ok_or("campo inválido");
    let mut body = decode(field("payload")?)?;
    if sha256(&body) != field("sha256")? {
        return Err("hash inválido");
    }
    let salt = decode(field("salt")?)?;
    let iv = decode(field("nonce")?)?;
    if field("encryption")? == "none" {
        if kind == Kind::Users || !salt.is_empty() || !iv.is_empty() {
            return Err("criptografia inválida");
        }
    } else {
        let password = password.ok_or("senha necessária")?;
        let key = key(password, &salt)?;
        let clear = key
            .open_in_place(nonce(&iv)?, aead::Aad::from(aad(kind)), &mut body)
            .map_err(|_| "senha ou arquivo inválido")?;
        let size = clear.len();
        body.truncate(size);
    }
    let payload = unpack(kind, &body)?;
    validate(kind.index(), &payload)?;
    if env["count"].as_u64() != Some(count(kind, &payload)? as u64) {
        return Err("contagem inválida");
    }
    Ok(payload)
}
